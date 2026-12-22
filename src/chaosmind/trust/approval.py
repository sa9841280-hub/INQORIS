"""Signed approvals bound to one manifest, one version and one run.

An approval is a JSON object plus an Ed25519 signature over its canonical
payload. A record without a valid signature is not an approval. There is no
unsigned fallback.

Binding rules enforced here:

- the signature key must be pinned in the trust store and active;
- the approval names the exact manifest hash and baseline id;
- the baseline version must not be below the store's floor (rollback);
- expiry is mandatory and the total lifetime is capped;
- the approval time must not be in the future beyond a small clock skew;
- a run nonce ties the approval to one verification run (replay resistance).

This module never creates or stores a private key. Approval creation lives
outside the runtime: ``sign_approval`` exists for provisioning and tests and
takes a seed that the caller must protect.
"""

from __future__ import annotations

import os

import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, List, Mapping, Optional

from . import ed25519
from .manifest import Manifest, canonical_json
from .truststore import TrustStore
from chaosmind.analysis.safety import (
    MAX_FILE_BYTES, MAX_JSON_DEPTH, json_depth, load_source,
)

SIGNATURE_HEX = re.compile(r"^[0-9a-f]{128}$")
NONCE_RE = re.compile(r"^[0-9a-f]{32,128}$")
PAYLOAD_KEYS = {"approval_id", "baseline_id", "baseline_version",
                "manifest_sha256", "approved_by", "approved_at",
                "expires_at", "run_nonce"}
ENVELOPE_KEYS = PAYLOAD_KEYS | {"key_id", "signature"}
DEFAULT_MAX_LIFETIME = timedelta(days=30)
DEFAULT_CLOCK_SKEW = timedelta(minutes=5)


class ApprovalError(ValueError):
    """Raised when an approval is malformed or fails verification."""


def _time(value: Any, name: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise ApprovalError(f"{name} must be a non-empty ISO-8601 string")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ApprovalError(f"{name} is not ISO-8601") from exc
    if parsed.tzinfo is None:
        raise ApprovalError(f"{name} must include a timezone")
    return parsed


@dataclass(frozen=True)
class SignedApproval:
    approval_id: str
    baseline_id: str
    baseline_version: int
    manifest_sha256: str
    approved_by: str
    approved_at: str
    expires_at: str
    run_nonce: str
    key_id: str
    signature: str

    def payload(self) -> dict:
        return {
            "approval_id": self.approval_id,
            "baseline_id": self.baseline_id,
            "baseline_version": self.baseline_version,
            "manifest_sha256": self.manifest_sha256,
            "approved_by": self.approved_by,
            "approved_at": self.approved_at,
            "expires_at": self.expires_at,
            "run_nonce": self.run_nonce,
        }

    def signed_bytes(self) -> bytes:
        return canonical_json(self.payload()).encode("utf-8")

    def to_mapping(self) -> dict:
        out = self.payload()
        out["key_id"] = self.key_id
        out["signature"] = self.signature
        return out

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "SignedApproval":
        if not isinstance(data, Mapping):
            raise ApprovalError("approval must be an object")
        if set(data) != ENVELOPE_KEYS:
            missing = sorted(ENVELOPE_KEYS - set(data))
            extra = sorted(set(data) - ENVELOPE_KEYS)
            raise ApprovalError(
                f"approval fields invalid; missing={missing} extra={extra}")
        for name in ("approval_id", "baseline_id", "manifest_sha256",
                     "approved_by", "approved_at", "expires_at", "run_nonce",
                     "key_id"):
            if type(data[name]) is not str or not data[name].strip():
                raise ApprovalError(f"{name} must be a non-empty plain string")
        if type(data["signature"]) is not str:
            raise ApprovalError("signature must be a string")
        if not isinstance(data["baseline_version"], int) \
                or isinstance(data["baseline_version"], bool) \
                or data["baseline_version"] < 1:
            raise ApprovalError("baseline_version must be an integer >= 1")
        if not NONCE_RE.match(data["run_nonce"]):
            raise ApprovalError("run_nonce must be 32-128 lowercase hex chars")
        if not SIGNATURE_HEX.match(data["signature"]):
            raise ApprovalError("signature must be 128 lowercase hex chars")
        if not re.match(r"^[0-9a-f]{64}$", data["manifest_sha256"]):
            raise ApprovalError("manifest_sha256 must be 64 lowercase hex chars")
        _time(data["approved_at"], "approved_at")
        _time(data["expires_at"], "expires_at")
        return cls(**{name: data[name] for name in ENVELOPE_KEYS})


@dataclass(frozen=True)
class ApprovalCheck:
    """Result of cryptographic approval verification."""

    ok: bool
    reasons: tuple
    approval_id: Optional[str]
    key_id: Optional[str]
    run_nonce: Optional[str]
    baseline_version: Optional[int]

    def require(self) -> "ApprovalCheck":
        if not self.ok:
            raise ApprovalError("; ".join(self.reasons))
        return self


def sign_approval(seed: bytes, *, approval_id: str, manifest: Manifest,
                  baseline_version: int, approved_by: str, approved_at: str,
                  expires_at: str, run_nonce: str) -> SignedApproval:
    """Provisioning/test helper. The caller owns and protects ``seed``."""
    public = ed25519.public_key(seed)
    unsigned = SignedApproval(
        approval_id=approval_id,
        baseline_id=manifest.baseline_id,
        baseline_version=baseline_version,
        manifest_sha256=manifest.computed_sha256,
        approved_by=approved_by,
        approved_at=approved_at,
        expires_at=expires_at,
        run_nonce=run_nonce,
        key_id=ed25519.key_id(public),
        signature="0" * 128,
    )
    signature = ed25519.sign(seed, unsigned.signed_bytes())
    return SignedApproval(**{**unsigned.__dict__, "signature": signature.hex()})


def verify_approval(approval: Any, manifest: Manifest, store: Any,
                    now: Optional[datetime] = None,
                    max_lifetime: timedelta = DEFAULT_MAX_LIFETIME,
                    clock_skew: timedelta = DEFAULT_CLOCK_SKEW) -> ApprovalCheck:
    """Verify signature and binding. Returns a result; never returns truthy data."""
    reasons: List[str] = []
    if not isinstance(store, TrustStore):
        return ApprovalCheck(False, ("no pinned trust store",), None, None,
                             None, None)
    if not isinstance(approval, SignedApproval):
        return ApprovalCheck(False, ("approval is not signed",), None, None,
                             None, None)
    if not isinstance(manifest, Manifest):
        return ApprovalCheck(False, ("manifest is not a Manifest",), None,
                             None, None, None)
    if now is not None and (not isinstance(now, datetime)
                            or now.tzinfo is None):
        return ApprovalCheck(False, ("verification time is malformed",), None,
                             None, None, None)

    # Direct construction can bypass from_mapping.  Validate fields before
    # any dict lookup, regex match, JSON serialisation or signature check.
    field_problems: List[str] = []
    for field_name in ("approval_id", "baseline_id", "manifest_sha256",
                       "approved_by", "approved_at", "expires_at",
                       "run_nonce", "key_id", "signature"):
        value = getattr(approval, field_name, None)
        if type(value) is not str or not value.strip():
            field_problems.append(
                f"approval field {field_name} must be a non-empty plain string")
    version = getattr(approval, "baseline_version", None)
    if type(version) is not int or version < 1:
        field_problems.append(
            "approval field baseline_version must be an integer >= 1")
    if field_problems:
        return ApprovalCheck(False, tuple(field_problems), None, None,
                             None, None)
    if not re.match(r"^[0-9a-f]{64}$", approval.manifest_sha256):
        reasons.append("approval manifest_sha256 is malformed")
    if not NONCE_RE.match(approval.run_nonce):
        reasons.append("run nonce is malformed")
    if not SIGNATURE_HEX.match(approval.signature):
        reasons.append("signature is malformed")

    if not manifest.hash_matches():
        reasons.append("manifest bytes do not match the declared hash")

    public = None
    pinned = store.key(approval.key_id)
    if pinned is None:
        reasons.append(f"approval key is not pinned: {approval.key_id[:16]}")
    else:
        public = pinned.public_key

    if approval.baseline_id != manifest.baseline_id:
        reasons.append("approval baseline id does not match the manifest")
    if approval.baseline_version != manifest.baseline_version:
        reasons.append("approval baseline version does not match the manifest")
    floor = store.min_version(manifest.baseline_id)
    if manifest.baseline_version < floor:
        reasons.append(
            f"baseline version {manifest.baseline_version} is below the "
            f"pinned floor {floor} (rollback)")
    if approval.manifest_sha256 != manifest.computed_sha256 \
            or approval.manifest_sha256 != manifest.declared_sha256:
        reasons.append("approval does not bind the manifest hash")

    current = now if now is not None else datetime.now(timezone.utc)
    try:
        approved_at = _time(approval.approved_at, "approved_at")
        expires_at = _time(approval.expires_at, "expires_at")
    except ApprovalError as exc:
        reasons.append(str(exc))
        approved_at = expires_at = None

    if approved_at is not None and expires_at is not None:
        if expires_at <= approved_at:
            reasons.append("approval expires before or at its approval time")
        if expires_at - approved_at > max_lifetime:
            reasons.append("approval lifetime exceeds the maximum")
        if current >= expires_at:
            reasons.append("approval is expired")
        if approved_at > current + clock_skew:
            reasons.append("approval time is in the future")
        if pinned is not None and not pinned.usable_at(approved_at):
            reasons.append("approval key was not active at approval time")
        if pinned is not None and not pinned.usable_at(current):
            reasons.append("approval key is not active now (revoked or expired)")

    if public is not None:
        try:
            signature = bytes.fromhex(approval.signature)
            if len(signature) != 64:
                raise ValueError("signature length")
            signed = approval.signed_bytes()
        except (TypeError, ValueError):
            reasons.append("approval signature or payload is malformed")
        else:
            if not ed25519.verify(public, signed, signature):
                reasons.append("approval signature is invalid")

    return ApprovalCheck(
        ok=not reasons,
        reasons=tuple(reasons),
        approval_id=approval.approval_id,
        key_id=approval.key_id,
        run_nonce=approval.run_nonce,
        baseline_version=approval.baseline_version,
    )


def _reject_duplicate_keys(pairs):
    seen = set()
    for key, _ in pairs:
        if key in seen:
            raise ApprovalError(f"duplicate JSON key: {key}")
        seen.add(key)
    return dict(pairs)


def load_signed_approval(path: str) -> SignedApproval:
    """Read an approval envelope. Read-only; fails closed."""
    try:
        read = load_source(
            os.path.dirname(path) or ".", os.path.basename(path),
            max_bytes=MAX_FILE_BYTES,
        )
    except (OSError, ValueError, TypeError) as exc:
        raise ApprovalError(f"cannot read approval: {exc}") from exc
    if read.status != "ok":
        raise ApprovalError(
            f"cannot read approval: {read.status}: {read.message}")
    if read.text is None:
        raise ApprovalError("approval is empty")
    try:
        data = json.loads(read.text, object_pairs_hook=_reject_duplicate_keys)
    except ApprovalError:
        raise
    except json.JSONDecodeError as exc:
        raise ApprovalError(f"invalid approval JSON: {exc}") from exc
    except (TypeError, ValueError) as exc:
        raise ApprovalError(f"invalid approval JSON: {exc}") from exc
    if json_depth(data) > MAX_JSON_DEPTH:
        raise ApprovalError(
            f"approval JSON exceeds maximum depth {MAX_JSON_DEPTH}")
    return SignedApproval.from_mapping(data)
