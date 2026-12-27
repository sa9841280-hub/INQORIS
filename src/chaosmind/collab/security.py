"""Password hashing, token helpers and input validation."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import unicodedata
from typing import Any, Dict, Optional, Tuple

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


SEALED_PREFIX_FERNET = "enc:v1:"
SEALED_PREFIX_STDLIB = "enc:s1:"
_LOCAL_MASTER_KEY_FILE = ".secret_master.key"


def is_sealed_secret(value: Any) -> bool:
    """Return True if *value* already carries a sealed-secret prefix."""
    return isinstance(value, str) and value.startswith(
        (SEALED_PREFIX_FERNET, SEALED_PREFIX_STDLIB))


def _derive_fernet_key(material: bytes) -> bytes:
    return base64.urlsafe_b64encode(hashlib.sha256(material).digest())


def _chmod_owner_only(path: str) -> None:
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _local_secret_key_bytes(db: Any = None) -> bytes:
    """Return a stable 32-byte URL-safe base64 Fernet key for local fallback."""
    db_path = getattr(db, "path", None) if db is not None else None
    if not db_path or str(db_path) == ":memory:":
        if db is not None:
            cached = getattr(db, "_local_secret_master_key", None)
            if isinstance(cached, bytes) and len(cached) > 0:
                return cached
            fresh = base64.urlsafe_b64encode(secrets.token_bytes(32))
            setattr(db, "_local_secret_master_key", fresh)
            return fresh
        return base64.urlsafe_b64encode(secrets.token_bytes(32))

    parent = os.path.dirname(os.path.abspath(str(db_path))) or "."
    key_path = os.path.join(parent, _LOCAL_MASTER_KEY_FILE)
    if os.path.exists(key_path):
        with open(key_path, "rb") as fh:
            raw = fh.read().strip()
        if raw:
            return raw
    os.makedirs(parent, exist_ok=True)
    key = base64.urlsafe_b64encode(secrets.token_bytes(32))
    tmp_path = key_path + ".tmp." + secrets.token_hex(6)
    with open(tmp_path, "wb") as fh:
        fh.write(key)
    _chmod_owner_only(tmp_path)
    try:
        os.replace(tmp_path, key_path)
    except OSError:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        with open(key_path, "rb") as fh:
            return fh.read().strip()
    _chmod_owner_only(key_path)
    return key


def _env_key_manager_if_configured() -> Optional[Any]:
    from .key_manager import EnvKeyManager
    km = EnvKeyManager()
    if km.list_key_ids():
        return km
    return None


def _stdlib_etm_encrypt(key_bytes: bytes, plaintext: str) -> str:
    raw_key = hashlib.sha256(key_bytes).digest()
    enc_key = hmac.new(raw_key, b"inqoris-enc", hashlib.sha256).digest()
    mac_key = hmac.new(raw_key, b"inqoris-mac", hashlib.sha256).digest()
    nonce = secrets.token_bytes(16)
    data = plaintext.encode("utf-8")
    out = bytearray(len(data))
    for i in range(0, len(data), 32):
        block = hmac.new(
            enc_key, nonce + (i // 32).to_bytes(4, "big"), hashlib.sha256
        ).digest()
        chunk = data[i:i + 32]
        for j, b in enumerate(chunk):
            out[i + j] = b ^ block[j]
    body = nonce + bytes(out)
    tag = hmac.new(mac_key, body, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(body + tag).decode("ascii")


def _stdlib_etm_decrypt(key_bytes: bytes, token: str) -> str:
    raw_key = hashlib.sha256(key_bytes).digest()
    enc_key = hmac.new(raw_key, b"inqoris-enc", hashlib.sha256).digest()
    mac_key = hmac.new(raw_key, b"inqoris-mac", hashlib.sha256).digest()
    raw = base64.urlsafe_b64decode(token.encode("ascii"))
    if len(raw) < 48:
        raise ValueError("sealed secret payload too short")
    body, tag = raw[:-32], raw[-32:]
    expected = hmac.new(mac_key, body, hashlib.sha256).digest()
    if not hmac.compare_digest(expected, tag):
        raise ValueError("sealed secret authentication failed")
    nonce, ct = body[:16], body[16:]
    out = bytearray(len(ct))
    for i in range(0, len(ct), 32):
        block = hmac.new(
            enc_key, nonce + (i // 32).to_bytes(4, "big"), hashlib.sha256
        ).digest()
        chunk = ct[i:i + 32]
        for j, b in enumerate(chunk):
            out[i + j] = b ^ block[j]
    return bytes(out).decode("utf-8")


def seal_secret(value: str, db: Any = None) -> str:
    """Encrypt a readable secret for at-rest storage in SQLite.

    Uses ``EnvKeyManager`` (``INQORIS_SECRET_KEY_V*`` or
    ``INQORIS_SECRET_MASTER_KEY``) when configured, otherwise falls back to a
    per-database owner-only ``.secret_master.key`` file (or an in-memory key
    for ``:memory:``). Uses Fernet when ``cryptography`` is installed and a
    stdlib Encrypt-then-MAC fallback only when it is absent.
    """
    if not isinstance(value, str) or not value or is_sealed_secret(value):
        return value
    km = _env_key_manager_if_configured()
    try:
        from cryptography.fernet import Fernet  # noqa: F401
        has_fernet = True
    except ImportError:
        has_fernet = False

    if km is not None:
        if has_fernet:
            from .key_manager import encrypt_with_manager
            return SEALED_PREFIX_FERNET + encrypt_with_manager(km, value)
        key_id = km.current_key_id()
        return f"{SEALED_PREFIX_STDLIB}{key_id}:{_stdlib_etm_encrypt(km.get_key_bytes(key_id), value)}"

    local_key = _local_secret_key_bytes(db)
    if has_fernet:
        from .key_manager import _fernet_encrypt
        return f"{SEALED_PREFIX_FERNET}local:{_fernet_encrypt(local_key, value)}"
    return f"{SEALED_PREFIX_STDLIB}local:{_stdlib_etm_encrypt(local_key, value)}"


def unseal_secret(value: str, db: Any = None) -> str:
    """Decrypt a sealed SQLite secret; returns legacy plaintext unchanged."""
    if not isinstance(value, str) or not value or not is_sealed_secret(value):
        return value
    if value.startswith(SEALED_PREFIX_FERNET):
        payload = value[len(SEALED_PREFIX_FERNET):]
        if ":" in payload:
            key_id, token = payload.split(":", 1)
            if key_id == "local":
                from .key_manager import _fernet_decrypt
                return _fernet_decrypt(_local_secret_key_bytes(db), token)
        km = _env_key_manager_if_configured()
        if km is None:
            raise ValueError(
                "cannot unseal secret: set INQORIS_SECRET_MASTER_KEY or INQORIS_SECRET_KEY_V*"
            )
        from .key_manager import decrypt_with_manager
        return decrypt_with_manager(km, payload)

    payload = value[len(SEALED_PREFIX_STDLIB):]
    if ":" not in payload:
        raise ValueError("malformed sealed secret")
    key_id, token = payload.split(":", 1)
    if key_id == "local":
        return _stdlib_etm_decrypt(_local_secret_key_bytes(db), token)
    km = _env_key_manager_if_configured()
    if km is None:
        raise ValueError(
            "cannot unseal secret: set INQORIS_SECRET_MASTER_KEY or INQORIS_SECRET_KEY_V*"
        )
    return _stdlib_etm_decrypt(km.get_key_bytes(key_id), token)


def seal_existing_plaintext_secrets(db: Any) -> Dict[str, int]:
    """Idempotently encrypt any legacy plaintext rows in self-bootstrapped tables.

    Called from ``Database.migrate()`` so schema version stays at ``32`` while
    upgrading ``user_mfa`` (``secret``, ``pending_secret``) and
    ``extension_trusted_signers`` (``secret`` for HMAC rows only; Ed25519
    public keys are left as-is).
    """
    counts = {"user_mfa": 0, "extension_trusted_signers": 0}
    with db._lock:
        tables = {
            row[0] for row in db.conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name IN ('user_mfa', 'extension_trusted_signers')"
            ).fetchall()
        }
        changed = False
        if "user_mfa" in tables:
            rows = db.conn.execute(
                "SELECT user_id, secret, pending_secret FROM user_mfa"
            ).fetchall()
            for row in rows:
                sec = row["secret"]
                pend = row["pending_secret"]
                new_sec = seal_secret(sec, db) if sec and not is_sealed_secret(sec) else sec
                new_pend = seal_secret(pend, db) if pend and not is_sealed_secret(pend) else pend
                if new_sec != sec or new_pend != pend:
                    db.conn.execute(
                        "UPDATE user_mfa SET secret = ?, pending_secret = ? "
                        "WHERE user_id = ?",
                        (new_sec, new_pend, row["user_id"]),
                    )
                    counts["user_mfa"] += 1
                    changed = True
        if "extension_trusted_signers" in tables:
            cols = {
                r[1] for r in db.conn.execute(
                    "PRAGMA table_info(extension_trusted_signers)"
                ).fetchall()
            }
            if "key_type" in cols:
                rows = db.conn.execute(
                    "SELECT key_id, secret, key_type FROM extension_trusted_signers"
                ).fetchall()
            else:
                rows = db.conn.execute(
                    "SELECT key_id, secret, 'hmac' AS key_type "
                    "FROM extension_trusted_signers"
                ).fetchall()
            for row in rows:
                ktype = (row["key_type"] or "hmac").lower()
                if ktype == "ed25519":
                    continue
                sec = row["secret"]
                if sec and not is_sealed_secret(sec):
                    db.conn.execute(
                        "UPDATE extension_trusted_signers SET secret = ? "
                        "WHERE key_id = ?",
                        (seal_secret(sec, db), row["key_id"]),
                    )
                    counts["extension_trusted_signers"] += 1
                    changed = True
        if changed:
            db.conn.commit()
    return counts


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
