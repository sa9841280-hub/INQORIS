"""Manifest integrity and authenticity for INQORIS extensions.

This module signs and verifies extension manifests. It uses HMAC-SHA256, an
established and maintained MAC construction (RFC 2104). A signature proves that
a trusted signer holding the shared secret approved the canonical manifest
representation. It does not make an extension safe to run; it only establishes
provenance.

Dependencies: standard library only (hashlib, hmac, json).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from typing import Any, Dict, Mapping, Optional, Tuple

from .errors import SignatureError, ValidationError

SIGNATURE_ALGORITHM = "hmac-sha256"
PRODUCTION_ENV_VAR = "INQORIS_REQUIRE_SIGNED_EXTENSIONS"
TRUSTED_KEYS_ENV_VAR = "INQORIS_EXTENSION_TRUSTED_KEYS"  # JSON: {key_id: secret}
SIGNING_KEY_ENV_VAR = "INQORIS_EXTENSION_SIGNING_KEY"

TRUST_STATES = ("unsigned", "signed-trusted", "signed-untrusted", "invalid")


def canonical_bytes(manifest: Any) -> bytes:
    """Return the canonical JSON bytes of a manifest (excluding signature)."""
    if not isinstance(manifest, dict):
        raise ValidationError("manifest must be a JSON object")
    payload = {k: v for k, v in manifest.items() if k != "signature"}
    try:
        text = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                          allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValidationError("manifest must be finite JSON data") from exc
    return text.encode("utf-8")


def _clean_signature(signature: Any) -> Dict[str, Any]:
    if not isinstance(signature, dict):
        raise SignatureError("signature must be a JSON object")
    algorithm = signature.get("algorithm")
    if algorithm != SIGNATURE_ALGORITHM:
        raise SignatureError("unsupported signature algorithm: %r" % algorithm)
    key_id = signature.get("key_id")
    if not isinstance(key_id, str) or not key_id.strip():
        raise SignatureError("signature key_id is required")
    value = signature.get("value")
    if not isinstance(value, str) or not value.strip():
        raise SignatureError("signature value is required")
    try:
        bytes.fromhex(value.strip())
    except ValueError as exc:
        raise SignatureError("signature value must be hex") from exc
    return {"algorithm": algorithm, "key_id": key_id.strip(),
            "value": value.strip()}


def sign_manifest(manifest: Mapping[str, Any], secret: str,
                  key_id: str = "default") -> Dict[str, Any]:
    """Return a copy of *manifest* carrying an HMAC-SHA256 signature."""
    if not isinstance(secret, str) or not secret:
        raise SignatureError("signing secret is required")
    if not isinstance(key_id, str) or not key_id.strip():
        raise SignatureError("key_id is required")
    result = dict(manifest)
    mac = hmac.new(secret.encode("utf-8"), canonical_bytes(manifest),
                   hashlib.sha256).hexdigest()
    result["signature"] = {
        "algorithm": SIGNATURE_ALGORITHM,
        "key_id": key_id.strip(),
        "value": mac,
    }
    return result


def verify_manifest_signature(
        manifest: Mapping[str, Any],
        trusted_keys: Optional[Mapping[str, str]] = None) -> Tuple[bool, str, str]:
    """Verify a manifest signature.

    Returns ``(ok, trust_state, reason)``. ``trust_state`` is one of
    ``TRUST_STATES``.
    """
    trusted_keys = trusted_keys or {}
    signature = manifest.get("signature")
    if signature is None:
        return (False, "unsigned", "manifest is not signed")
    try:
        cleaned = _clean_signature(signature)
    except SignatureError as exc:
        return (False, "invalid", str(exc))
    key_id = cleaned["key_id"]
    secret = trusted_keys.get(key_id)
    if secret is None:
        return (False, "signed-untrusted", "signer %s is not trusted" % key_id)
    expected = hmac.new(secret.encode("utf-8"), canonical_bytes(manifest),
                        hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, cleaned["value"]):
        return (False, "invalid", "signature does not match the manifest")
    return (True, "signed-trusted", "signature verified for signer %s" % key_id)


def trusted_keys_from_env() -> Dict[str, str]:
    """Load trusted signer keys from the environment."""
    raw = os.environ.get(TRUSTED_KEYS_ENV_VAR, "")
    if not raw.strip():
        return {}
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    result: Dict[str, str] = {}
    for key, value in data.items():
        if isinstance(key, str) and isinstance(value, str) and value:
            result[key] = value
    return result


def signing_secret_from_env() -> Optional[str]:
    value = os.environ.get(SIGNING_KEY_ENV_VAR, "")
    return value if value else None


def require_signed() -> bool:
    """Whether the current environment requires signed manifests."""
    value = os.environ.get(PRODUCTION_ENV_VAR, "")
    return value.strip().lower() in ("1", "true", "yes", "on")


def is_production_mode() -> bool:
    return os.environ.get("INQORIS_ENV", "").strip().lower() == "production"
