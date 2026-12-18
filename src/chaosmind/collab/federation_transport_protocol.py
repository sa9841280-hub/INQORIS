"""Protocol constants and validation for the federation transport."""

from __future__ import annotations

import hashlib
import json
import secrets
from datetime import datetime, timezone
from typing import Any, Dict

PROTOCOL_NAME = "chaosmind-federation-transport/1"
TRANSPORT_PATH = "/federation-transport"
PROTOCOL_VERSION = 1
ALLOWED_METHODS = {"ping", "status", "discover", "export", "import"}
MAX_REQUEST_ID_LENGTH = 64
MAX_NONCE_LENGTH = 32
MAX_FIELD_LENGTH = 500
TIMESTAMP_TOLERANCE_SECONDS = 300


def canonical_json(value: Any) -> bytes:
    """Return a deterministic JSON encoding used for signatures."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    """Return the lowercase SHA-256 hex digest of ``data``."""
    return hashlib.sha256(data).hexdigest()


def new_request_id() -> str:
    return secrets.token_hex(16)


def new_nonce() -> str:
    return secrets.token_hex(16)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _require_text(value: Any, field: str, max_length: int = MAX_FIELD_LENGTH) -> str:
    if not isinstance(value, str) or not value or len(value) > max_length:
        raise ValueError(f"{field} is invalid")
    return value


def validate_timestamp(value: Any) -> datetime:
    if not isinstance(value, str):
        raise ValueError("timestamp must be a string")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("timestamp is invalid") from exc
    if parsed.tzinfo is None:
        raise ValueError("timestamp must include a timezone")
    return parsed


def check_message_shape(message: Any, kind: str) -> None:
    """Validate the common envelope of a request or response."""
    if not isinstance(message, dict):
        raise ValueError(f"{kind} must be an object")
    if message.get("protocol") != PROTOCOL_NAME:
        raise ValueError("protocol is not supported")
    if message.get("version") != PROTOCOL_VERSION:
        raise ValueError("version is not supported")
    request_id = _require_text(message.get("request_id"), "request_id", MAX_REQUEST_ID_LENGTH)
    if not isinstance(request_id, str) or len(request_id) < 8:
        raise ValueError("request_id is too short")
    for field in ("from_installation", "target_installation"):
        value = _require_text(message.get(field), field, 128)
        if len(value) < 16:
            raise ValueError(f"{field} is too short")
    if kind == "request":
        if message.get("path") != TRANSPORT_PATH:
            raise ValueError("path is invalid")
        method = _require_text(message.get("method"), "method")
        if method not in ALLOWED_METHODS:
            raise ValueError("method is not supported")
        nonce = _require_text(message.get("nonce"), "nonce", MAX_NONCE_LENGTH)
        if len(nonce) < 16:
            raise ValueError("nonce is too short")
        timestamp = validate_timestamp(message.get("timestamp"))
        now = datetime.now(timezone.utc)
        if abs((now - timestamp).total_seconds()) > TIMESTAMP_TOLERANCE_SECONDS:
            raise ValueError("timestamp is out of range")
    if kind == "request":
        _require_text(message.get("content_type"), "content_type")
        payload = message.get("payload")
        if not isinstance(payload, dict):
            raise ValueError("payload must be an object")
        payload_hash = _require_text(message.get("payload_hash"), "payload_hash")
        if payload_hash != sha256_hex(canonical_json(payload)):
            raise ValueError("payload_hash does not match payload")
        signature = _require_text(message.get("signature"), "signature")
        if len(signature) != 128:
            raise ValueError("signature is invalid")
        key_fingerprint = _require_text(message.get("key_fingerprint"), "key_fingerprint", 128)
        if len(key_fingerprint) != 64:
            raise ValueError("key_fingerprint is invalid")
    else:
        for field in ("from_installation", "target_installation"):
            _require_text(message.get(field), field, 128)
        for field in ("timestamp", "nonce"):
            _require_text(message.get(field), field, 64)
        _require_text(message.get("request_id"), "request_id", MAX_REQUEST_ID_LENGTH)
        _require_text(message.get("status"), "status")
        payload = message.get("payload")
        if not isinstance(payload, dict):
            raise ValueError("payload must be an object")
        payload_hash = _require_text(message.get("payload_hash"), "payload_hash")
        if payload_hash != sha256_hex(canonical_json(payload)):
            raise ValueError("payload_hash does not match payload")
        signature = _require_text(message.get("signature"), "signature")
        if len(signature) != 128:
            raise ValueError("signature is invalid")
