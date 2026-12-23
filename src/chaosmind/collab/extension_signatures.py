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

try:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey, Ed25519PublicKey)
    from cryptography.exceptions import InvalidSignature as _InvalidSignature
    _CRYPTO_AVAILABLE = True
except Exception:  # noqa: BLE001
    _CRYPTO_AVAILABLE = False
    _InvalidSignature = Exception

SIGNATURE_ALGORITHM = "hmac-sha256"
ED25519_ALGORITHM = "ed25519"
SUPPORTED_ALGORITHMS = (SIGNATURE_ALGORITHM, ED25519_ALGORITHM)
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
    if algorithm not in SUPPORTED_ALGORITHMS:
        raise SignatureError("unsupported signature algorithm: %r" % algorithm)
    if algorithm == ED25519_ALGORITHM and not _CRYPTO_AVAILABLE:
        raise SignatureError("ed25519 support requires the cryptography package")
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


def sign_manifest(manifest: Mapping[str, Any], secret: Optional[str] = None,
                  key_id: str = "default",
                  algorithm: str = SIGNATURE_ALGORITHM,
                  private_key: Optional[str] = None) -> Dict[str, Any]:
    """Return a copy of *manifest* carrying a signature.

    ``algorithm`` is ``"hmac-sha256"`` (default) or ``"ed25519"``.
    For HMAC, ``secret`` is the shared secret. For Ed25519, ``private_key``
    (or ``secret``) is a hex-encoded 32-byte private seed.
    """
    if not isinstance(key_id, str) or not key_id.strip():
        raise SignatureError("key_id is required")
    if algorithm == ED25519_ALGORITHM:
        if not _CRYPTO_AVAILABLE:
            raise SignatureError(
                "ed25519 support requires the cryptography package")
        material = private_key if private_key is not None else secret
        if not isinstance(material, str) or not material:
            raise SignatureError("private key is required")
        try:
            seed = bytes.fromhex(material.strip())
        except ValueError as exc:
            raise SignatureError("private key must be hex") from exc
        if len(seed) != 32:
            raise SignatureError("ed25519 private key must be 32 bytes")
        key = Ed25519PrivateKey.from_private_bytes(seed)
        sig = key.sign(canonical_bytes(manifest))
        result = dict(manifest)
        result["signature"] = {
            "algorithm": ED25519_ALGORITHM,
            "key_id": key_id.strip(),
            "value": sig.hex(),
        }
        return result
    if algorithm != SIGNATURE_ALGORITHM:
        raise SignatureError("unsupported algorithm: %r" % algorithm)
    if not isinstance(secret, str) or not secret:
        raise SignatureError("signing secret is required")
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
    algorithm = cleaned["algorithm"]
    key_id = cleaned["key_id"]
    material = trusted_keys.get(key_id)
    if material is None:
        return (False, "signed-untrusted",
                "signer %s is not trusted" % key_id)
    if algorithm == SIGNATURE_ALGORITHM:
        expected = hmac.new(material.encode("utf-8"),
                            canonical_bytes(manifest), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, cleaned["value"]):
            return (False, "invalid",
                    "signature does not match the manifest")
        return (True, "signed-trusted",
                "hmac-sha256 signature verified for signer %s" % key_id)
    if algorithm == ED25519_ALGORITHM:
        if not _CRYPTO_AVAILABLE:
            return (False, "invalid",
                    "ed25519 support requires the cryptography package")
        try:
            public_bytes = bytes.fromhex(material.strip())
            public_key = Ed25519PublicKey.from_public_bytes(public_bytes)
            sig_bytes = bytes.fromhex(cleaned["value"])
            public_key.verify(sig_bytes, canonical_bytes(manifest))
        except Exception as exc:  # noqa: BLE001
            return (False, "invalid",
                    "ed25519 signature does not match: %s" % exc)
        return (True, "signed-trusted",
                "ed25519 signature verified for signer %s" % key_id)
    return (False, "invalid", "unsupported signature algorithm")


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
