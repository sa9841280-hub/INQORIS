"""Password hashing, token helpers and input validation."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import unicodedata
from typing import Any, Dict, Tuple

from .errors import ValidationError

USERNAME_RE = re.compile(r"^[A-Za-z0-9_-]{3,32}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")

DEFAULT_PASSWORD_ITERATIONS = 210_000

ALLOWED_UPLOAD_EXTENSIONS = {
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".json": "application/json",
    ".csv": "text/csv",
    ".tsv": "text/tab-separated-values",
    ".py": "text/x-python",
    ".c": "text/x-c",
    ".h": "text/x-c",
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".log": "text/plain",
}

MAX_TEXT_CHARS = 200_000
MAX_METADATA_BYTES = 32_000


def generate_id() -> str:
    return secrets.token_hex(16)


def generate_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


_SECRET_ENV_NAMES = (
    "INQORIS_SECRET_MASTER_KEY",
    "INQORIS_SECRET_KEY",
    "GROQ_API_KEY",
    "AWS_SECRET_ACCESS_KEY",
)
_SENSITIVE_KEY_NAMES = {
    "api_key", "apikey", "authorization", "password", "secret", "token",
    "access_token", "refresh_token", "private_key", "recovery_code",
    "totp_secret", "lease_token",
}


def _known_secret_values() -> list:
    values = set()
    for name in _SECRET_ENV_NAMES:
        raw = os.environ.get(name)
        if isinstance(raw, str) and len(raw) >= 4:
            values.add(raw)
    for name, raw in os.environ.items():
        if (name.startswith("INQORIS_SECRET_KEY_V")
                and isinstance(raw, str) and len(raw) >= 4):
            values.add(raw)
    raw = os.environ.get("INQORIS_EXTENSION_TRUSTED_KEYS")
    if raw:
        try:
            parsed = json.loads(raw)
        except (TypeError, ValueError):
            parsed = None
        if isinstance(parsed, dict):
            for value in parsed.values():
                if isinstance(value, str) and len(value) >= 4:
                    values.add(value)
    return sorted(values, key=len, reverse=True)


def redact_text(text: Any) -> Any:
    """Remove known secret values and common bearer/assignment forms."""
    if not isinstance(text, str):
        return text
    redacted = text
    for secret in _known_secret_values():
        if secret in redacted:
            redacted = redacted.replace(secret, "[REDACTED]")
    redacted = re.sub(
        r"(?i)(bearer\s+)([A-Za-z0-9._~+/=-]{8,})", r"\1[REDACTED]", redacted)
    redacted = re.sub(
        r"(?i)\b(api[_-]?key|access[_-]?token|refresh[_-]?token|"
        r"secret|password|token|authorization)\b(\s*[:=]\s*)([^\s,;\"']+)",
        r"\1\2[REDACTED]", redacted)
    return redacted


def _sensitive_key(name: Any) -> bool:
    low = str(name).strip().lower()
    if low in _SENSITIVE_KEY_NAMES:
        return True
    return low.endswith(("_secret", "_password", "_api_key", "_token",
                         "_private_key", "_recovery_code"))


def redact_data(value: Any) -> Any:
    """Return a JSON-safe copy with secret-like keys and known secrets hidden."""
    if isinstance(value, dict):
        return {
            key: ("[REDACTED]" if _sensitive_key(key) else redact_data(item))
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact_data(item) for item in value]
    if isinstance(value, tuple):
        return [redact_data(item) for item in value]
    if isinstance(value, str):
        return redact_text(value)
    return value


def hash_password(password: str, salt_hex: str | None = None,
                  iterations: int = DEFAULT_PASSWORD_ITERATIONS) -> Tuple[str, str, int]:
    if salt_hex is None:
        salt_hex = secrets.token_hex(16)
    salt = bytes.fromhex(salt_hex)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, int(iterations)
    )
    return salt_hex, digest.hex(), int(iterations)


def verify_password(password: str, salt_hex: str, expected_hex: str,
                    iterations: int) -> bool:
    try:
        salt = bytes.fromhex(salt_hex)
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt, int(iterations)
        )
    except (ValueError, TypeError):
        # Still do comparable work to reduce timing differences on bad records.
        hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), b"invalid-salt",
                            DEFAULT_PASSWORD_ITERATIONS)
        return False
    return hmac.compare_digest(digest.hex(), expected_hex)


def validate_username(username: Any) -> str:
    if not isinstance(username, str) or not USERNAME_RE.match(username):
        raise ValidationError(
            "username must be 3-32 characters using letters, numbers, underscore or hyphen"
        )
    return username


def validate_email(email: Any) -> str:
    if not isinstance(email, str):
        raise ValidationError("email must be a string")
    value = email.strip().lower()
    if len(value) > 254 or not EMAIL_RE.match(value):
        raise ValidationError("email address is not valid")
    return value


def validate_password(password: Any) -> str:
    if not isinstance(password, str):
        raise ValidationError("password must be a string")
    if len(password) < 8:
        raise ValidationError("password must be at least 8 characters")
    if len(password) > 256:
        raise ValidationError("password is too long")
    return password


def clean_text(value: Any, field: str, *, max_length: int,
               allow_empty: bool = False) -> str:
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ValidationError(field + " must be a string")
    text = value.strip()
    if "\x00" in text:
        raise ValidationError(field + " contains a null byte")
    if not allow_empty and not text:
        raise ValidationError(field + " is required")
    if len(text) > max_length:
        raise ValidationError(field + " exceeds maximum length")
    return text


def slugify(value: str, fallback: str = "item") -> str:
    normalized = unicodedata.normalize("NFKD", value)
    normalized = normalized.encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", normalized).strip("-")
    slug = re.sub(r"-{2,}", "-", slug)
    if not slug:
        slug = fallback
    return slug[:60].strip("-") or fallback


def validate_slug(value: Any, field: str = "slug") -> str:
    if not isinstance(value, str):
        raise ValidationError(field + " must be a string")
    value = value.strip().lower()
    if len(value) > 60 or not SLUG_RE.match(value):
        raise ValidationError(field + " must use lowercase letters, numbers and single hyphens")
    return value


def sanitize_filename(filename: Any) -> str:
    if not isinstance(filename, str):
        raise ValidationError("filename must be a string")
    name = filename.strip()
    if not name or len(name) > 200 or "\x00" in name:
        raise ValidationError("filename is invalid")
    if any(ord(ch) < 32 or ch in '"\'' for ch in name):
        raise ValidationError("filename contains unsafe characters")
    if "/" in name or "\\" in name:
        raise ValidationError("filename must not contain path separators")
    if name in (".", "..") or name.startswith("."):
        raise ValidationError("hidden or dot filenames are not allowed")
    base, dot, ext = name.rpartition(".")
    if not dot or not base:
        raise ValidationError("filename must include a base name and extension")
    ext_lower = "." + ext.lower()
    if ext_lower not in ALLOWED_UPLOAD_EXTENSIONS:
        raise ValidationError("file type is not allowed: " + ext_lower)
    return name


def content_type_for(filename: str) -> str:
    _, dot, ext = filename.rpartition(".")
    return ALLOWED_UPLOAD_EXTENSIONS.get("." + ext.lower(), "application/octet-stream")


def public_user(row: Any) -> Dict[str, Any]:
    if row is None:
        return None
    try:
        email_verified = bool(row["email_verified"])
    except (KeyError, IndexError, TypeError):
        email_verified = False
    return {
        "id": row["id"],
        "username": row["username"],
        "display_name": row["display_name"],
        "bio": row["bio"],
        "created_at": row["created_at"],
        "email_verified": email_verified,
    }
