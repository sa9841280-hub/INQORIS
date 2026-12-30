"""User accounts, authentication, sessions and profiles."""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import secrets
import sqlite3
import struct
import time
import urllib.parse
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from .errors import ConflictError, NotFoundError, PlatformError, UnauthorizedError, ValidationError
from .mail import MailTransportError, build_mail_transport
from .security import (
    clean_text,
    generate_id,
    generate_token,
    hash_password,
    hash_token,
    public_user,
    seal_secret,
    unseal_secret,
    validate_email,
    validate_password,
    validate_username,
    verify_password,
)

AUTH_LOGGER = logging.getLogger("chaosmind.auth")

DEFAULT_LOGIN_MAX_FAILURES = 5
DEFAULT_LOGIN_LOCKOUT_SECONDS = 300
DEFAULT_LOGIN_MAX_LOCK_RECORDS = 10_000
_LOCKED_MESSAGE = "too many failed login attempts; try again later"

PASSWORD_RESET_TOKEN_BYTES = 32
DEFAULT_PASSWORD_RESET_TTL_SECONDS = 900
DEFAULT_PASSWORD_RESET_MAX_RECORDS = 10_000
RESET_TOKEN_ERROR_MESSAGE = "password reset token is invalid or expired"

EMAIL_VERIFICATION_TOKEN_BYTES = 32
DEFAULT_EMAIL_VERIFICATION_TTL_SECONDS = 900
DEFAULT_EMAIL_VERIFICATION_MAX_RECORDS = 10_000
EMAIL_VERIFICATION_TOKEN_ERROR_MESSAGE = "email verification token is invalid or expired"


def _email_verification_settings() -> tuple[int, int]:
    return (
        _env_positive_int("CHAOSMIND_EMAIL_VERIFICATION_TTL_SECONDS",
                          DEFAULT_EMAIL_VERIFICATION_TTL_SECONDS),
        _env_positive_int("CHAOSMIND_EMAIL_VERIFICATION_MAX_RECORDS",
                          DEFAULT_EMAIL_VERIFICATION_MAX_RECORDS),
    )


def _password_reset_settings() -> tuple[int, int]:
    return (
        _env_positive_int("CHAOSMIND_PASSWORD_RESET_TTL_SECONDS",
                          DEFAULT_PASSWORD_RESET_TTL_SECONDS),
        _env_positive_int("CHAOSMIND_PASSWORD_RESET_MAX_RECORDS",
                          DEFAULT_PASSWORD_RESET_MAX_RECORDS),
    )


def _env_positive_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw.strip())
    except ValueError:
        AUTH_LOGGER.warning("invalid %s=%r; using default %d", name, raw, default)
        return default
    if value < 1:
        AUTH_LOGGER.warning("non-positive %s=%r; using default %d", name, raw, default)
        return default
    return value


def _login_lockout_settings() -> tuple[int, int, int]:
    return (
        _env_positive_int("CHAOSMIND_LOGIN_MAX_FAILURES", DEFAULT_LOGIN_MAX_FAILURES),
        _env_positive_int("CHAOSMIND_LOGIN_LOCKOUT_SECONDS", DEFAULT_LOGIN_LOCKOUT_SECONDS),
        _env_positive_int("CHAOSMIND_LOGIN_MAX_LOCK_RECORDS", DEFAULT_LOGIN_MAX_LOCK_RECORDS),
    )


def _ensure_login_lockout_table(conn: Any) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS login_attempts ("
        "account_key TEXT PRIMARY KEY, "
        "failed_count INTEGER NOT NULL DEFAULT 0, "
        "locked_until REAL, "
        "updated_at REAL NOT NULL)"
    )


def _lockout_key(user_id: Optional[str], normalized_identifier: str) -> str:
    raw = ("user:" + user_id) if user_id else ("id:" + normalized_identifier)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _prune_login_attempts(conn: Any, now: float, idle_seconds: float,
                          max_records: int) -> None:
    cutoff = now - max(float(idle_seconds), 60.0)
    conn.execute(
        "DELETE FROM login_attempts "
        "WHERE updated_at <= ? AND (locked_until IS NULL OR locked_until <= ?)",
        (cutoff, now),
    )
    count_row = conn.execute("SELECT COUNT(*) FROM login_attempts").fetchone()
    total = int(count_row[0]) if count_row else 0
    if total >= max_records:
        overflow = total - max_records + 1
        conn.execute(
            "DELETE FROM login_attempts WHERE account_key IN ("
            "SELECT account_key FROM login_attempts "
            "ORDER BY updated_at ASC LIMIT ?)",
            (overflow,),
        )


def _ensure_password_reset_table(conn: Any) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS password_reset_tokens ("
        "token_hash TEXT PRIMARY KEY, "
        "user_id TEXT NOT NULL, "
        "created_at REAL NOT NULL, "
        "expires_at REAL NOT NULL, "
        "used_at REAL)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_password_reset_user "
        "ON password_reset_tokens(user_id)"
    )


def _prune_password_reset_tokens(conn: Any, now: float,
                                 max_records: int) -> None:
    conn.execute(
        "DELETE FROM password_reset_tokens "
        "WHERE expires_at <= ? OR used_at IS NOT NULL",
        (now,),
    )
    count_row = conn.execute(
        "SELECT COUNT(*) FROM password_reset_tokens").fetchone()
    total = int(count_row[0]) if count_row else 0
    if total >= max_records:
        overflow = total - max_records + 1
        conn.execute(
            "DELETE FROM password_reset_tokens WHERE token_hash IN ("
            "SELECT token_hash FROM password_reset_tokens "
            "ORDER BY created_at ASC LIMIT ?)",
            (overflow,),
        )


def _ensure_email_verification_table(conn: Any) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS email_verification_tokens ("
        "token_hash TEXT PRIMARY KEY, "
        "user_id TEXT NOT NULL, "
        "created_at REAL NOT NULL, "
        "expires_at REAL NOT NULL, "
        "used_at REAL)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_email_verification_user "
        "ON email_verification_tokens(user_id)"
    )


def _ensure_email_verified_column(conn: Any) -> None:
    columns = {row[1] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
    if "email_verified" in columns:
        return
    try:
        conn.execute(
            "ALTER TABLE users ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 0")
    except sqlite3.OperationalError as exc:
        if "duplicate column" not in str(exc).lower():
            raise


def _ensure_email_verification_schema(conn: Any) -> None:
    _ensure_email_verification_table(conn)
    _ensure_email_verified_column(conn)


def _prune_email_verification_tokens(conn: Any, now: float,
                                     max_records: int) -> None:
    conn.execute(
        "DELETE FROM email_verification_tokens "
        "WHERE expires_at <= ? OR used_at IS NOT NULL",
        (now,),
    )
    count_row = conn.execute(
        "SELECT COUNT(*) FROM email_verification_tokens").fetchone()
    total = int(count_row[0]) if count_row else 0
    if total >= max_records:
        overflow = total - max_records + 1
        conn.execute(
            "DELETE FROM email_verification_tokens WHERE token_hash IN ("
            "SELECT token_hash FROM email_verification_tokens "
            "ORDER BY created_at ASC LIMIT ?)",
            (overflow,),
        )


# ---------------------------------------------------------------------------
# Round 38 TOTP two-factor authentication (standard library only)
# ---------------------------------------------------------------------------
TOTP_DIGITS = 6
TOTP_PERIOD_SECONDS = 30
TOTP_DRIFT_STEPS = 1
MFA_ISSUER = "INQORIS"
MFA_RECOVERY_CODE_COUNT = 10
DEFAULT_MFA_CHALLENGE_TTL_SECONDS = 300
DEFAULT_MFA_CHALLENGE_MAX_ATTEMPTS = 5
DEFAULT_MFA_MAX_CHALLENGE_RECORDS = 10_000
MFA_CHALLENGE_ERROR_MESSAGE = "mfa challenge is invalid or expired"
MFA_INVALID_CODE_MESSAGE = "invalid mfa code"
MFA_NOT_PENDING_MESSAGE = "no pending mfa enrollment"
MFA_ALREADY_ENABLED_MESSAGE = "mfa is already enabled"
MFA_NOT_ENABLED_MESSAGE = "mfa is not enabled"


def _mfa_settings() -> tuple[int, int, int]:
    return (
        _env_positive_int("CHAOSMIND_MFA_CHALLENGE_TTL_SECONDS",
                          DEFAULT_MFA_CHALLENGE_TTL_SECONDS),
        _env_positive_int("CHAOSMIND_MFA_CHALLENGE_MAX_ATTEMPTS",
                          DEFAULT_MFA_CHALLENGE_MAX_ATTEMPTS),
        _env_positive_int("CHAOSMIND_MFA_MAX_CHALLENGE_RECORDS",
                          DEFAULT_MFA_MAX_CHALLENGE_RECORDS),
    )


def _ensure_mfa_tables(conn: Any) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS user_mfa ("
        "user_id TEXT PRIMARY KEY, "
        "secret TEXT, "
        "pending_secret TEXT, "
        "created_at REAL NOT NULL, "
        "updated_at REAL NOT NULL, "
        "activated_at REAL)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS mfa_recovery_codes ("
        "user_id TEXT NOT NULL, "
        "code_hash TEXT NOT NULL, "
        "created_at REAL NOT NULL, "
        "used_at REAL, "
        "PRIMARY KEY (user_id, code_hash))"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS mfa_challenges ("
        "token_hash TEXT PRIMARY KEY, "
        "user_id TEXT NOT NULL, "
        "created_at REAL NOT NULL, "
        "expires_at REAL NOT NULL, "
        "failed_attempts INTEGER NOT NULL DEFAULT 0, "
        "used_at REAL)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_mfa_recovery_user "
        "ON mfa_recovery_codes(user_id)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_mfa_challenges_user "
        "ON mfa_challenges(user_id)"
    )


def _prune_mfa_challenges(conn: Any, now: float, max_records: int) -> None:
    conn.execute(
        "DELETE FROM mfa_challenges "
        "WHERE expires_at <= ? OR used_at IS NOT NULL",
        (now,),
    )
    count_row = conn.execute(
        "SELECT COUNT(*) FROM mfa_challenges").fetchone()
    total = int(count_row[0]) if count_row else 0
    if total >= max_records:
        overflow = total - max_records + 1
        conn.execute(
            "DELETE FROM mfa_challenges WHERE token_hash IN ("
            "SELECT token_hash FROM mfa_challenges "
            "ORDER BY created_at ASC LIMIT ?)",
            (overflow,),
        )


def generate_totp_secret() -> str:
    """Return a fresh 160-bit TOTP secret encoded as unpadded Base32."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _totp_key(secret: str) -> bytes:
    normalized = str(secret).strip().upper().replace(" ", "")
    padding = "=" * ((8 - len(normalized) % 8) % 8)
    return base64.b32decode(normalized + padding, casefold=True)


def _totp_code_for_counter(secret: str, counter: int) -> str:
    digest = hmac.new(
        _totp_key(secret), struct.pack(">Q", int(counter)), hashlib.sha1
    ).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return ("%0" + str(TOTP_DIGITS) + "d") % (value % (10 ** TOTP_DIGITS))


def totp_code(secret: str, timestamp: Optional[float] = None) -> str:
    """Return the 6-digit RFC 6238 TOTP code for a timestamp."""
    if timestamp is None:
        timestamp = time.time()
    counter = int(float(timestamp) // TOTP_PERIOD_SECONDS)
    return _totp_code_for_counter(secret, counter)


def verify_totp(secret: str, code: Any, timestamp: float,
                drift_steps: int = TOTP_DRIFT_STEPS) -> bool:
    """Verify a 6-digit SHA-1 TOTP code with inclusive step drift."""
    if not isinstance(secret, str) or not secret:
        return False
    if not isinstance(code, str):
        return False
    normalized = code.strip().replace(" ", "")
    if len(normalized) != TOTP_DIGITS or not normalized.isdigit():
        return False
    matched = False
    try:
        counter = int(float(timestamp) // TOTP_PERIOD_SECONDS)
        for step in range(-int(drift_steps), int(drift_steps) + 1):
            current = counter + step
            if current < 0:
                continue
            expected = _totp_code_for_counter(secret, current)
            if hmac.compare_digest(normalized, expected):
                matched = True
    except Exception:
        return False
    return matched


def _generate_recovery_codes(count: int = MFA_RECOVERY_CODE_COUNT) -> list[str]:
    codes: list[str] = []
    seen: set[str] = set()
    while len(codes) < count:
        raw = secrets.token_hex(5).upper()
        formatted = raw[:5] + "-" + raw[5:]
        if formatted not in seen:
            seen.add(formatted)
            codes.append(formatted)
    return codes


def _normalize_recovery_code(code: str) -> str:
    return code.strip().upper().replace("-", "").replace(" ", "")


def _hash_recovery_code(code: str) -> str:
    return hashlib.sha256(
        _normalize_recovery_code(code).encode("utf-8")).hexdigest()


class AuthMixin:

    def _create_session(self, conn: Any, user_id: str) -> Dict[str, Any]:
        raw_token = generate_token()
        session_id = self.new_id()
        created = self.now_iso()
        expires = self.iso_after(self.session_ttl_seconds)
        conn.execute(
            "INSERT INTO sessions(id, user_id, token_hash, created_at, expires_at, "
            "revoked_at, last_seen_at) VALUES (?, ?, ?, ?, ?, NULL, ?)",
            (session_id, user_id, hash_token(raw_token), created, expires, created),
        )
        return {"session_id": session_id, "token": raw_token,
                "created_at": created, "expires_at": expires}

    def register(self, username: str, email: str, password: str,
                 display_name: Optional[str] = None) -> Dict[str, Any]:
        username = validate_username(username)
        email = validate_email(email)
        password = validate_password(password)
        display = clean_text(display_name or username, "display_name",
                             max_length=80)
        with self.db.transaction() as conn:
            _ensure_email_verification_schema(conn)
            existing = conn.execute(
                "SELECT id FROM users WHERE username = ? COLLATE NOCASE OR email = ? COLLATE NOCASE",
                (username, email),
            ).fetchone()
            if existing is not None:
                raise ConflictError("username or email is already registered")
            user_id = self.new_id()
            salt, digest, iterations = hash_password(
                password, iterations=self.password_iterations)
            now = self.now_iso()
            conn.execute(
                "INSERT INTO users(id, username, email, display_name, bio, "
                "password_hash, password_salt, password_iterations, is_active, "
                "created_at, updated_at) VALUES (?, ?, ?, ?, '', ?, ?, ?, 1, ?, ?)",
                (user_id, username, email, display, digest, salt, iterations, now, now),
            )
            self._activity(conn, user_id, "user.registered", target_type="user",
                           target_id=user_id, summary="registered account " + username)
            session = self._create_session(conn, user_id)
            row = self._user_row(conn, user_id)
            result = {
                "user": public_user(row),
                "token": session["token"],
                "session_id": session["session_id"],
                "expires_at": session["expires_at"],
            }
        result["email_verification"] = self._issue_email_verification(
            user_id, email, username)
        return result

    def _login_now(self) -> float:
        clock = getattr(self, "_login_clock", None)
        return float(clock()) if clock is not None else time.time()

    def _check_login_lock(self, conn: Any, account_key: str, now: float,
                          lockout_seconds: int) -> None:
        try:
            _ensure_login_lockout_table(conn)
            attempt = conn.execute(
                "SELECT failed_count, locked_until FROM login_attempts "
                "WHERE account_key = ?",
                (account_key,),
            ).fetchone()
        except sqlite3.Error as exc:
            AUTH_LOGGER.warning("login lockout read failed: %s",
                                type(exc).__name__)
            raise PlatformError(_LOCKED_MESSAGE, code="rate_limited",
                                status=429)
        if attempt is None or attempt["locked_until"] is None:
            return
        locked_until = float(attempt["locked_until"])
        if locked_until - now > max(lockout_seconds * 2, 60):
            AUTH_LOGGER.warning(
                "login lockout clock skew detected (locked_until=%.1f, now=%.1f); resetting lock",
                locked_until, now,
            )
            try:
                conn.execute("DELETE FROM login_attempts WHERE account_key = ?",
                             (account_key,))
            except sqlite3.Error as exc:
                AUTH_LOGGER.warning("login lockout reset failed: %s", exc)
            return
        if locked_until > now:
            raise PlatformError(_LOCKED_MESSAGE, code="rate_limited", status=429)

    def _record_login_failure(self, conn: Any, account_key: str, now: float,
                              max_failures: int, lockout_seconds: int,
                              max_records: int) -> bool:
        try:
            _ensure_login_lockout_table(conn)
            _prune_login_attempts(conn, now, lockout_seconds, max_records)
            row = conn.execute(
                "SELECT failed_count, locked_until FROM login_attempts "
                "WHERE account_key = ?",
                (account_key,),
            ).fetchone()
            failed = 0
            if row is not None:
                prev_lock = row["locked_until"]
                if prev_lock is None or float(prev_lock) > now:
                    failed = int(row["failed_count"])
            failed += 1
            locked_until: Optional[float] = None
            is_locked = False
            if failed >= max_failures:
                locked_until = now + lockout_seconds
                is_locked = True
            conn.execute(
                "INSERT INTO login_attempts(account_key, failed_count, locked_until, updated_at) "
                "VALUES (?, ?, ?, ?) "
                "ON CONFLICT(account_key) DO UPDATE SET "
                "failed_count = excluded.failed_count, "
                "locked_until = excluded.locked_until, "
                "updated_at = excluded.updated_at",
                (account_key, failed, locked_until, now),
            )
            return is_locked
        except sqlite3.Error as exc:
            AUTH_LOGGER.warning("login lockout update failed: %s", exc)
            return False

    def _clear_login_lock(self, conn: Any, account_key: str) -> None:
        try:
            _ensure_login_lockout_table(conn)
            conn.execute("DELETE FROM login_attempts WHERE account_key = ?",
                         (account_key,))
        except sqlite3.Error as exc:
            AUTH_LOGGER.warning("login lockout clear failed: %s", exc)


    def _active_mfa_secret(self, conn: Any, user_id: str) -> Optional[str]:
        _ensure_mfa_tables(conn)
        row = conn.execute(
            "SELECT secret FROM user_mfa WHERE user_id = ?", (user_id,)
        ).fetchone()
        if row is not None and row["secret"]:
            return unseal_secret(str(row["secret"]), self.db)
        return None

    def _match_recovery_code(self, conn: Any, user_id: str,
                             code: Any) -> Optional[str]:
        if not isinstance(code, str):
            return None
        normalized = _normalize_recovery_code(code)
        if not normalized:
            return None
        candidate = hashlib.sha256(
            normalized.encode("utf-8")).hexdigest()
        rows = conn.execute(
            "SELECT code_hash FROM mfa_recovery_codes "
            "WHERE user_id = ? AND used_at IS NULL",
            (user_id,),
        ).fetchall()
        matched: Optional[str] = None
        for row in rows:
            if hmac.compare_digest(str(row["code_hash"]), candidate):
                matched = str(row["code_hash"])
        return matched

    def _create_mfa_challenge(self, conn: Any, user_id: str,
                              now: float) -> tuple[str, float, int, int]:
        ttl, max_attempts, max_records = _mfa_settings()
        _ensure_mfa_tables(conn)
        _prune_mfa_challenges(conn, now, max_records)
        raw = generate_token()
        expires_at = now + ttl
        conn.execute(
            "INSERT INTO mfa_challenges(token_hash, user_id, created_at, "
            "expires_at, failed_attempts, used_at) "
            "VALUES (?, ?, ?, ?, 0, NULL)",
            (hash_token(raw), user_id, now, expires_at),
        )
        return raw, expires_at, ttl, max_attempts

    def _clear_mfa_challenges(self, conn: Any, user_id: str) -> None:
        try:
            _ensure_mfa_tables(conn)
            conn.execute(
                "DELETE FROM mfa_challenges WHERE user_id = ?", (user_id,))
        except sqlite3.Error as exc:
            AUTH_LOGGER.warning(
                "mfa challenge clear on password reset failed: %s", exc)

    def mfa_enroll_start(self, actor_id: Optional[str]) -> Dict[str, Any]:
        """Create a pending TOTP secret for the signed-in user."""
        now = self._login_now()
        secret = generate_totp_secret()
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            _ensure_mfa_tables(conn)
            existing = conn.execute(
                "SELECT secret FROM user_mfa WHERE user_id = ?",
                (actor["id"],),
            ).fetchone()
            if existing is not None and existing["secret"]:
                raise ConflictError(MFA_ALREADY_ENABLED_MESSAGE)
            conn.execute(
                "INSERT INTO user_mfa(user_id, secret, pending_secret, "
                "created_at, updated_at, activated_at) "
                "VALUES (?, NULL, ?, ?, ?, NULL) "
                "ON CONFLICT(user_id) DO UPDATE SET "
                "pending_secret = excluded.pending_secret, "
                "updated_at = excluded.updated_at",
                (actor["id"], seal_secret(secret, self.db), now, now),
            )
            self._activity(
                conn, actor["id"], "auth.mfa_enrollment_started",
                target_type="user", target_id=actor["id"],
                summary="started mfa enrollment",
            )
            account = actor["username"]
            label = urllib.parse.quote(
                MFA_ISSUER + ":" + account, safe="")
            issuer = urllib.parse.quote(MFA_ISSUER, safe="")
            uri = (
                "otpauth://totp/%s?secret=%s&issuer=%s"
                "&algorithm=SHA1&digits=%d&period=%d"
                % (label, secret, issuer, TOTP_DIGITS, TOTP_PERIOD_SECONDS)
            )
            return {
                "secret": secret,
                "otpauth_uri": uri,
                "issuer": MFA_ISSUER,
                "account": account,
                "digits": TOTP_DIGITS,
                "period": TOTP_PERIOD_SECONDS,
                "algorithm": "SHA1",
            }

    def mfa_enroll_confirm(self, actor_id: Optional[str],
                           code: Any) -> Dict[str, Any]:
        """Activate pending TOTP MFA after proving one code."""
        now = self._login_now()
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            _ensure_mfa_tables(conn)
            row = conn.execute(
                "SELECT secret, pending_secret FROM user_mfa "
                "WHERE user_id = ?",
                (actor["id"],),
            ).fetchone()
            if row is None or not row["pending_secret"]:
                raise ConflictError(MFA_NOT_PENDING_MESSAGE)
            stored_pending = str(row["pending_secret"])
            pending = unseal_secret(stored_pending, self.db)
            if not verify_totp(pending, code, now):
                raise UnauthorizedError(MFA_INVALID_CODE_MESSAGE)
            codes = _generate_recovery_codes()
            cursor = conn.execute(
                "UPDATE user_mfa SET secret = ?, pending_secret = NULL, "
                "activated_at = ?, updated_at = ? "
                "WHERE user_id = ? AND pending_secret = ?",
                (seal_secret(pending, self.db), now, now, actor["id"], stored_pending),
            )
            if int(cursor.rowcount or 0) != 1:
                raise ConflictError(MFA_NOT_PENDING_MESSAGE)
            conn.execute(
                "DELETE FROM mfa_recovery_codes WHERE user_id = ?",
                (actor["id"],),
            )
            for recovery_code in codes:
                conn.execute(
                    "INSERT INTO mfa_recovery_codes(user_id, code_hash, "
                    "created_at, used_at) VALUES (?, ?, ?, NULL)",
                    (actor["id"], _hash_recovery_code(recovery_code), now),
                )
            self._activity(
                conn, actor["id"], "auth.mfa_enabled",
                target_type="user", target_id=actor["id"],
                summary="enabled mfa",
            )
            return {
                "mfa_enabled": True,
                "recovery_codes": codes,
                "recovery_code_count": len(codes),
            }

    def verify_mfa_challenge(self, challenge: Any,
                             code: Any) -> Dict[str, Any]:
        """Complete MFA sign-in with a TOTP or recovery code."""
        if not isinstance(challenge, str) or not challenge.strip():
            raise UnauthorizedError(MFA_CHALLENGE_ERROR_MESSAGE)
        now = self._login_now()
        _ttl, max_attempts, _max_records = _mfa_settings()
        token_hash = hash_token(challenge.strip())
        error: Optional[PlatformError] = None
        with self.db.transaction() as conn:
            _ensure_mfa_tables(conn)
            row = conn.execute(
                "SELECT * FROM mfa_challenges WHERE token_hash = ?",
                (token_hash,),
            ).fetchone()
            if (row is None or row["used_at"] is not None
                    or float(row["expires_at"]) <= now):
                error = UnauthorizedError(MFA_CHALLENGE_ERROR_MESSAGE)
            else:
                user_id = row["user_id"]
                user = self._user_row(conn, user_id)
                mfa = conn.execute(
                    "SELECT secret FROM user_mfa WHERE user_id = ?",
                    (user_id,),
                ).fetchone()
                if (user is None or not user["is_active"]
                        or mfa is None or not mfa["secret"]):
                    conn.execute(
                        "UPDATE mfa_challenges SET used_at = ? "
                        "WHERE token_hash = ?",
                        (now, token_hash),
                    )
                    error = UnauthorizedError(MFA_CHALLENGE_ERROR_MESSAGE)
                else:
                    secret = unseal_secret(str(mfa["secret"]), self.db)
                    matched_totp = (
                        verify_totp(secret, code, now)
                        if isinstance(code, str) else False
                    )
                    recovery_hash = None
                    if not matched_totp:
                        recovery_hash = self._match_recovery_code(
                            conn, user_id, code)
                    if matched_totp or recovery_hash is not None:
                        cursor = conn.execute(
                            "UPDATE mfa_challenges SET used_at = ? "
                            "WHERE token_hash = ? AND used_at IS NULL",
                            (now, token_hash),
                        )
                        if int(cursor.rowcount or 0) != 1:
                            error = UnauthorizedError(
                                MFA_CHALLENGE_ERROR_MESSAGE)
                        elif recovery_hash is not None:
                            rcursor = conn.execute(
                                "UPDATE mfa_recovery_codes SET used_at = ? "
                                "WHERE user_id = ? AND code_hash = ? "
                                "AND used_at IS NULL",
                                (now, user_id, recovery_hash),
                            )
                            if int(rcursor.rowcount or 0) != 1:
                                error = UnauthorizedError(
                                    MFA_CHALLENGE_ERROR_MESSAGE)
                            else:
                                session = self._create_session(conn, user_id)
                                self._activity(
                                    conn, user_id, "auth.login",
                                    target_type="user", target_id=user_id,
                                    summary="signed in with mfa recovery code",
                                )
                                return {
                                    "user": public_user(user),
                                    "token": session["token"],
                                    "session_id": session["session_id"],
                                    "expires_at": session["expires_at"],
                                    "mfa_verified": True,
                                    "mfa_method": "recovery",
                                }
                        else:
                            session = self._create_session(conn, user_id)
                            self._activity(
                                conn, user_id, "auth.login",
                                target_type="user", target_id=user_id,
                                summary="signed in with mfa",
                            )
                            return {
                                "user": public_user(user),
                                "token": session["token"],
                                "session_id": session["session_id"],
                                "expires_at": session["expires_at"],
                                "mfa_verified": True,
                                "mfa_method": "totp",
                            }
                    else:
                        attempts = int(row["failed_attempts"] or 0) + 1
                        if attempts >= max_attempts:
                            conn.execute(
                                "UPDATE mfa_challenges SET failed_attempts = ?, "
                                "used_at = ? WHERE token_hash = ?",
                                (attempts, now, token_hash),
                            )
                            error = UnauthorizedError(
                                MFA_CHALLENGE_ERROR_MESSAGE)
                        else:
                            conn.execute(
                                "UPDATE mfa_challenges SET failed_attempts = ? "
                                "WHERE token_hash = ?",
                                (attempts, token_hash),
                            )
                            error = UnauthorizedError(MFA_INVALID_CODE_MESSAGE)
        if error is not None:
            raise error
        raise UnauthorizedError(MFA_CHALLENGE_ERROR_MESSAGE)

    def disable_mfa(self, actor_id: Optional[str], password: Any,
                    code: Any) -> Dict[str, Any]:
        """Disable active MFA after checking the password and a valid code."""
        if not isinstance(password, str) or not isinstance(code, str):
            raise ValidationError("password and code are required")
        now = self._login_now()
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            _ensure_mfa_tables(conn)
            row = conn.execute(
                "SELECT secret FROM user_mfa "
                "WHERE user_id = ? AND secret IS NOT NULL",
                (actor["id"],),
            ).fetchone()
            if row is None:
                raise ConflictError(MFA_NOT_ENABLED_MESSAGE)
            if not verify_password(password, actor["password_salt"],
                                    actor["password_hash"],
                                    actor["password_iterations"]):
                raise UnauthorizedError("current password is incorrect")
            secret = unseal_secret(str(row["secret"]), self.db)
            matched_totp = verify_totp(secret, code, now)
            recovery_hash = None
            if not matched_totp:
                recovery_hash = self._match_recovery_code(
                    conn, actor["id"], code)
            if not matched_totp and recovery_hash is None:
                raise UnauthorizedError(MFA_INVALID_CODE_MESSAGE)
            conn.execute(
                "DELETE FROM user_mfa WHERE user_id = ?", (actor["id"],))
            conn.execute(
                "DELETE FROM mfa_recovery_codes WHERE user_id = ?",
                (actor["id"],))
            conn.execute(
                "DELETE FROM mfa_challenges WHERE user_id = ?",
                (actor["id"],))
            self._activity(
                conn, actor["id"], "auth.mfa_disabled",
                target_type="user", target_id=actor["id"],
                summary="disabled mfa",
            )
            return {"mfa_disabled": True, "mfa_enabled": False}

    def issue_password_reset_token(self, identifier: str) -> Dict[str, Any]:
        """Operator helper: issue one single-use password reset token."""
        if not isinstance(identifier, str) or not identifier.strip():
            raise ValidationError("identifier is required")
        ttl_seconds, max_records = _password_reset_settings()
        now = self._login_now()
        raw_token = generate_token(PASSWORD_RESET_TOKEN_BYTES)
        token_hash = hash_token(raw_token)
        with self.db.transaction() as conn:
            _ensure_password_reset_table(conn)
            row = conn.execute(
                "SELECT id, username, email, is_active FROM users "
                "WHERE username = ? COLLATE NOCASE OR email = ? COLLATE NOCASE",
                (identifier.strip(), identifier.strip().lower()),
            ).fetchone()
            if row is None or not row["is_active"]:
                raise NotFoundError("user not found")
            _prune_password_reset_tokens(conn, now, max_records)
            conn.execute(
                "INSERT INTO password_reset_tokens(token_hash, user_id, "
                "created_at, expires_at, used_at) VALUES (?, ?, ?, ?, NULL)",
                (token_hash, row["id"], now, now + ttl_seconds),
            )
            self._activity(conn, row["id"], "auth.password_reset_issued",
                           target_type="user", target_id=row["id"],
                           summary="issued password reset token")
            return {
                "token": raw_token,
                "user_id": row["id"],
                "username": row["username"],
                "expires_at": now + ttl_seconds,
                "expires_in_seconds": ttl_seconds,
            }

    def _clear_password_reset_lockouts(self, conn: Any, user_id: str) -> None:
        try:
            _ensure_login_lockout_table(conn)
            keys = {_lockout_key(user_id, "")}
            row = conn.execute(
                "SELECT username, email FROM users WHERE id = ?", (user_id,)
            ).fetchone()
            if row is not None:
                for value in (row["username"], row["email"]):
                    if isinstance(value, str) and value:
                        keys.add(_lockout_key(user_id, value.lower()))
                        keys.add(_lockout_key(None, value.lower()))
            for key in keys:
                conn.execute(
                    "DELETE FROM login_attempts WHERE account_key = ?", (key,))
        except sqlite3.Error as exc:
            AUTH_LOGGER.warning(
                "login lockout clear on password reset failed: %s", exc)

    def reset_password(self, token: str, new_password: str) -> Dict[str, Any]:
        """Consume a single-use reset token and set a new password."""
        if not isinstance(token, str) or not token:
            raise ValidationError(RESET_TOKEN_ERROR_MESSAGE)
        new_password = validate_password(new_password)
        now = self._login_now()
        token_hash = hash_token(token)
        with self.db.transaction() as conn:
            _ensure_password_reset_table(conn)
            row = conn.execute(
                "SELECT token_hash, user_id, expires_at, used_at "
                "FROM password_reset_tokens WHERE token_hash = ?",
                (token_hash,),
            ).fetchone()
            if (row is None or row["used_at"] is not None
                    or float(row["expires_at"]) <= now):
                raise ValidationError(RESET_TOKEN_ERROR_MESSAGE)
            user_id = row["user_id"]
        salt, digest, iterations = hash_password(
            new_password, iterations=self.password_iterations)
        with self.db.transaction() as conn:
            _ensure_password_reset_table(conn)
            now = self._login_now()
            cursor = conn.execute(
                "UPDATE password_reset_tokens SET used_at = ? "
                "WHERE token_hash = ? AND used_at IS NULL AND expires_at > ?",
                (now, token_hash, now),
            )
            if int(cursor.rowcount or 0) != 1:
                raise ValidationError(RESET_TOKEN_ERROR_MESSAGE)
            updated = conn.execute(
                "UPDATE users SET password_hash = ?, password_salt = ?, "
                "password_iterations = ?, updated_at = ? WHERE id = ?",
                (digest, salt, iterations, self.now_iso(), user_id),
            )
            if int(updated.rowcount or 0) != 1:
                raise ValidationError(RESET_TOKEN_ERROR_MESSAGE)
            self._clear_password_reset_lockouts(conn, user_id)
            self._clear_mfa_challenges(conn, user_id)
            session_cursor = conn.execute(
                "UPDATE sessions SET revoked_at = ? "
                "WHERE user_id = ? AND revoked_at IS NULL",
                (self.now_iso(), user_id),
            )
            self._activity(conn, user_id, "auth.password_reset",
                           target_type="user", target_id=user_id,
                           summary="reset password and revoked sessions")
            return {
                "password_reset": True,
                "sessions_revoked": session_cursor.rowcount,
            }

    def _send_mail_safely(self, to: str, subject: str, body: str) -> Dict[str, Any]:
        transport = None
        try:
            transport = build_mail_transport(self.data_dir)
            transport.send(to, subject, body)
            return {"sent": True,
                    "transport": getattr(transport, "name", "unknown"),
                    "delivery_error": None}
        except Exception as exc:
            name = getattr(transport, "name", "unknown")
            AUTH_LOGGER.warning(
                "mail delivery failed via %s: %s", name, type(exc).__name__)
            if isinstance(exc, MailTransportError) and str(exc):
                detail = str(exc)
            else:
                detail = "mail transport failed (%s)" % type(exc).__name__
            return {"sent": False, "transport": name,
                    "delivery_error": detail[:300]}

    def _issue_email_verification(self, user_id: str, email: str,
                                  username: str) -> Dict[str, Any]:
        now = self._login_now()
        ttl_seconds, max_records = _email_verification_settings()
        raw_token = generate_token(EMAIL_VERIFICATION_TOKEN_BYTES)
        token_hash = hash_token(raw_token)
        with self.db.transaction() as conn:
            _ensure_email_verification_schema(conn)
            _prune_email_verification_tokens(conn, now, max_records)
            conn.execute(
                "INSERT INTO email_verification_tokens(token_hash, user_id, "
                "created_at, expires_at, used_at) VALUES (?, ?, ?, ?, NULL)",
                (token_hash, user_id, now, now + ttl_seconds),
            )
            self._activity(conn, user_id, "auth.email_verification_requested",
                           target_type="user", target_id=user_id,
                           summary="requested email verification")
        subject = "Verify your INQORIS email address"
        body = (
            "Hello %s,\n\n"
            "Use this token to verify the email address for your INQORIS account:\n\n"
            "Verification token: %s\n\n"
            "This token expires in %d seconds and works once.\n"
            "If you did not create this account, ignore this message.\n"
        ) % (username, raw_token, ttl_seconds)
        delivery = self._send_mail_safely(email, subject, body)
        return {
            "verification_sent": delivery["sent"],
            "transport": delivery["transport"],
            "delivery_error": delivery["delivery_error"],
            "expires_at": now + ttl_seconds,
            "expires_in_seconds": ttl_seconds,
        }

    def request_email_verification(self, actor_id: Optional[str]) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            _ensure_email_verification_schema(conn)
            actor = self._require_actor(conn, actor_id)
            if bool(actor["email_verified"]):
                return {
                    "verification_sent": False,
                    "already_verified": True,
                    "transport": None,
                    "delivery_error": None,
                    "user": public_user(actor),
                }
            user_id = actor["id"]
            email = actor["email"]
            username = actor["username"]
            user_view = public_user(actor)
        result = self._issue_email_verification(user_id, email, username)
        result["already_verified"] = False
        result["user"] = user_view
        return result

    def verify_email(self, token: Any) -> Dict[str, Any]:
        if not isinstance(token, str) or not token:
            raise ValidationError(EMAIL_VERIFICATION_TOKEN_ERROR_MESSAGE)
        now = self._login_now()
        token_hash = hash_token(token)
        with self.db.transaction() as conn:
            _ensure_email_verification_schema(conn)
            row = conn.execute(
                "SELECT token_hash, user_id, expires_at, used_at "
                "FROM email_verification_tokens WHERE token_hash = ?",
                (token_hash,),
            ).fetchone()
            if (row is None or row["used_at"] is not None
                    or float(row["expires_at"]) <= now):
                raise ValidationError(EMAIL_VERIFICATION_TOKEN_ERROR_MESSAGE)
            user_id = row["user_id"]
            cursor = conn.execute(
                "UPDATE email_verification_tokens SET used_at = ? "
                "WHERE token_hash = ? AND used_at IS NULL AND expires_at > ?",
                (now, token_hash, now),
            )
            if int(cursor.rowcount or 0) != 1:
                raise ValidationError(EMAIL_VERIFICATION_TOKEN_ERROR_MESSAGE)
            updated = conn.execute(
                "UPDATE users SET email_verified = 1, updated_at = ? WHERE id = ?",
                (self.now_iso(), user_id),
            )
            if int(updated.rowcount or 0) != 1:
                raise ValidationError(EMAIL_VERIFICATION_TOKEN_ERROR_MESSAGE)
            conn.execute(
                "UPDATE email_verification_tokens SET used_at = ? "
                "WHERE user_id = ? AND used_at IS NULL",
                (now, user_id),
            )
            self._activity(conn, user_id, "auth.email_verified",
                           target_type="user", target_id=user_id,
                           summary="verified email address")
            user = self._user_row(conn, user_id)
            return {"email_verified": True, "user": public_user(user)}

    def clear_login_lockout(self, identifier: str) -> int:
        """Operator helper: clear stored failed-login lock state for one account."""
        if not isinstance(identifier, str) or not identifier.strip():
            return 0
        normalized = identifier.strip().lower()
        with self.db.transaction() as conn:
            _ensure_login_lockout_table(conn)
            row = conn.execute(
                "SELECT id FROM users WHERE username = ? COLLATE NOCASE OR email = ? COLLATE NOCASE",
                (identifier.strip(), normalized),
            ).fetchone()
            keys = [_lockout_key(None, normalized)]
            if row is not None:
                keys.append(_lockout_key(row["id"], normalized))
            deleted = 0
            for key in keys:
                cur = conn.execute(
                    "DELETE FROM login_attempts WHERE account_key = ?", (key,))
                deleted += int(cur.rowcount or 0)
            return deleted

    def login(self, identifier: str, password: str) -> Dict[str, Any]:
        if not isinstance(identifier, str) or not isinstance(password, str):
            raise UnauthorizedError("invalid credentials")
        identifier = identifier.strip()
        normalized = identifier.lower()
        now = self._login_now()
        max_failures, lockout_seconds, max_records = _login_lockout_settings()
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE username = ? COLLATE NOCASE OR email = ? COLLATE NOCASE",
                (identifier, normalized),
            ).fetchone()
            account_key = _lockout_key(row["id"] if row is not None else None, normalized)
            try:
                self._check_login_lock(conn, account_key, now, lockout_seconds)
            except sqlite3.Error as exc:
                AUTH_LOGGER.warning("login lockout read failed: %s",
                                    type(exc).__name__)
                raise PlatformError(_LOCKED_MESSAGE, code="rate_limited",
                                    status=429)

        # Verify password outside the DB transaction so hashing does not hold
        # the SQLite lock, and commit failure counts in their own transaction
        # so raising UnauthorizedError never rolls back login_attempts.
        if row is None:
            hash_password(password, iterations=self.password_iterations)
            with self.db.transaction() as conn:
                self._record_login_failure(
                    conn, account_key, now, max_failures, lockout_seconds, max_records)
            raise UnauthorizedError("invalid credentials")
        ok = verify_password(password, row["password_salt"],
                             row["password_hash"], row["password_iterations"])
        if not ok or not row["is_active"]:
            with self.db.transaction() as conn:
                self._record_login_failure(
                    conn, account_key, now, max_failures, lockout_seconds, max_records)
            raise UnauthorizedError("invalid credentials")
        with self.db.transaction() as conn:
            self._clear_login_lock(conn, account_key)
            if self._active_mfa_secret(conn, row["id"]) is not None:
                raw_challenge, expires_at, ttl, max_attempts = (
                    self._create_mfa_challenge(conn, row["id"], now))
                self._activity(
                    conn, row["id"], "auth.mfa_challenge_issued",
                    target_type="user", target_id=row["id"],
                    summary="issued mfa sign-in challenge",
                )
                return {
                    "mfa_required": True,
                    "challenge": raw_challenge,
                    "expires_at": datetime.fromtimestamp(
                        expires_at, timezone.utc).isoformat(),
                    "expires_in_seconds": ttl,
                    "max_attempts": max_attempts,
                }
            session = self._create_session(conn, row["id"])
            self._activity(conn, row["id"], "auth.login", target_type="user",
                           target_id=row["id"], summary="signed in")
            return {
                "user": public_user(row),
                "token": session["token"],
                "session_id": session["session_id"],
                "expires_at": session["expires_at"],
            }

    def _session_from_token(self, conn: Any, token: Optional[str]) -> Any:
        if not token or not isinstance(token, str):
            raise UnauthorizedError("authentication is required")
        row = conn.execute(
            "SELECT * FROM sessions WHERE token_hash = ?",
            (hash_token(token),),
        ).fetchone()
        if row is None or row["revoked_at"] is not None:
            raise UnauthorizedError("session is invalid or revoked")
        if row["expires_at"] <= self.now_iso():
            raise UnauthorizedError("session has expired")
        return row

    def authenticate(self, token: Optional[str]) -> Dict[str, Any]:
        """Return the authenticated user row as a dict, with session id."""
        if isinstance(token, str) and token.startswith("inq_"):
            return self.authenticate_api_key(token)
        with self.db.transaction() as conn:
            session = self._session_from_token(conn, token)
            user = self._user_row(conn, session["user_id"])
            if user is None or not user["is_active"]:
                raise UnauthorizedError("account is inactive")
            conn.execute("UPDATE sessions SET last_seen_at = ? WHERE id = ?",
                         (self.now_iso(), session["id"]))
            data = dict(user)
            data["_session_id"] = session["id"]
            return data

    def optional_user(self, token: Optional[str]) -> Optional[Dict[str, Any]]:
        if not token:
            return None
        try:
            return self.authenticate(token)
        except UnauthorizedError:
            return None

    def logout(self, token: Optional[str]) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            session = self._session_from_token(conn, token)
            now = self.now_iso()
            conn.execute("UPDATE sessions SET revoked_at = ? WHERE id = ?",
                         (now, session["id"]))
            self._activity(conn, session["user_id"], "auth.logout",
                           target_type="session", target_id=session["id"],
                           summary="signed out")
            return {"logged_out": True}

    def logout_all(self, actor_id: Optional[str]) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            now = self.now_iso()
            cursor = conn.execute(
                "UPDATE sessions SET revoked_at = ? "
                "WHERE user_id = ? AND revoked_at IS NULL",
                (now, actor["id"]),
            )
            self._activity(conn, actor["id"], "auth.logout_all",
                           target_type="user", target_id=actor["id"],
                           summary="revoked all sessions")
            return {"sessions_revoked": cursor.rowcount}

    def list_sessions(self, actor_id: Optional[str]) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            rows = conn.execute(
                "SELECT * FROM sessions WHERE user_id = ? ORDER BY created_at DESC",
                (actor["id"],),
            ).fetchall()
            now = self.now_iso()
            items = []
            for row in rows:
                active = row["revoked_at"] is None and row["expires_at"] > now
                items.append({
                    "id": row["id"],
                    "created_at": row["created_at"],
                    "expires_at": row["expires_at"],
                    "revoked_at": row["revoked_at"],
                    "last_seen_at": row["last_seen_at"],
                    "active": active,
                })
            return {"sessions": items}

    def create_api_key(self, actor_id: Optional[str], user_email: str,
                       name: str, scope: str = "read",
                       expires_days: Optional[int] = None) -> Dict[str, Any]:
        import secrets as _secrets
        from datetime import timedelta
        clean_name = (name or "").strip()
        if not clean_name:
            raise ValidationError("name is required")
        if scope not in ("read", "write"):
            raise ValidationError("scope must be read or write")
        raw_key = "inq_" + _secrets.token_urlsafe(32)
        prefix = raw_key[:12]
        with self.db.transaction() as conn:
            user = conn.execute(
                "SELECT * FROM users WHERE email = ? COLLATE NOCASE",
                (user_email.strip(),)).fetchone()
            if user is None:
                raise NotFoundError("user not found")
            dup = conn.execute(
                "SELECT 1 FROM api_keys WHERE user_id = ? AND name = ?",
                (user["id"], clean_name)).fetchone()
            if dup is not None:
                raise ConflictError("api key name already exists for this user")
            from .plans import get_plan
            plan = None
            try:
                plan = get_plan(self.db)
            except Exception:
                plan = None
            limit = None
            if isinstance(plan, dict):
                limit = (plan.get("limits") or {}).get("max_api_keys")
                if limit is None:
                    limit = (plan.get("limits") or {}).get("api_keys")
            if limit is not None:
                count = conn.execute(
                    "SELECT COUNT(*) FROM api_keys WHERE user_id = ?",
                    (user["id"],)).fetchone()[0]
                if int(count) >= int(limit):
                    raise ValidationError(
                        "api key limit reached for this plan (%d)" % int(limit))
            now = self.now_iso()
            expires_at = None
            if expires_days is not None and expires_days > 0:
                expires_at = (datetime.now(timezone.utc) +
                              timedelta(days=int(expires_days))).isoformat()
            key_id = self.new_id()
            conn.execute(
                "INSERT INTO api_keys(id, user_id, name, key_hash, key_prefix, "
                "scope, created_at, expires_at, revoked_at, last_used_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL)",
                (key_id, user["id"], clean_name, hash_token(raw_key), prefix,
                 scope, now, expires_at))
            self._activity(conn, user["id"], "apikey.create",
                           target_type="api_key", target_id=key_id,
                           summary="created api key %s" % clean_name,
                           metadata={"name": clean_name, "scope": scope,
                                     "prefix": prefix})
            return {"key": raw_key, "prefix": prefix, "name": clean_name,
                    "scope": scope, "expires_at": expires_at,
                    "user_id": user["id"]}

    def create_api_key_for_actor(self, actor_id: str, name: str, scope: str = "read",
                                expires_days: Optional[int] = None) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            user = self._require_actor(conn, actor_id)
        return self.create_api_key(actor_id=actor_id, user_email=user["email"],
                                  name=name, scope=scope,
                                  expires_days=expires_days)

    def list_api_keys_for_actor(self, actor_id: str) -> list:
        with self.db.transaction() as conn:
            user = self._require_actor(conn, actor_id)
        return self.list_api_keys(user_email=user["email"])

    def revoke_api_key_for_actor(self, actor_id: str, prefix: str) -> int:
        with self.db.transaction() as conn:
            user = self._require_actor(conn, actor_id)
            row = conn.execute(
                "SELECT * FROM api_keys WHERE key_prefix = ? AND user_id = ?",
                (prefix, user["id"])).fetchone()
        if row is None:
            raise NotFoundError("api key not found")
        return self.revoke_api_key(prefix=prefix)

    def list_api_keys(self, user_email: Optional[str] = None) -> list:
        with self.db.transaction() as conn:
            if user_email:
                rows = conn.execute(
                    "SELECT k.*, u.email AS owner_email, u.username AS owner_username "
                    "FROM api_keys k JOIN users u ON u.id = k.user_id "
                    "WHERE u.email = ? COLLATE NOCASE ORDER BY k.created_at DESC",
                    (user_email.strip(),)).fetchall()
            else:
                rows = conn.execute(
                    "SELECT k.*, u.email AS owner_email, u.username AS owner_username "
                    "FROM api_keys k JOIN users u ON u.id = k.user_id "
                    "ORDER BY k.created_at DESC").fetchall()
            out = []
            for r in rows:
                out.append({
                    "id": r["id"],
                    "name": r["name"],
                    "prefix": r["key_prefix"],
                    "owner": r["owner_email"],
                    "scope": r["scope"],
                    "created_at": r["created_at"],
                    "expires_at": r["expires_at"],
                    "revoked_at": r["revoked_at"],
                    "last_used_at": r["last_used_at"],
                })
            return out

    def revoke_api_key(self, prefix: Optional[str] = None,
                       name: Optional[str] = None) -> int:
        if not prefix and not name:
            raise ValidationError("prefix or name is required")
        with self.db.transaction() as conn:
            if prefix:
                rows = conn.execute(
                    "SELECT * FROM api_keys WHERE key_prefix = ?", (prefix,)).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM api_keys WHERE name = ?", (name,)).fetchall()
            count = 0
            for r in rows:
                if r["revoked_at"] is None:
                    conn.execute(
                        "UPDATE api_keys SET revoked_at = ? WHERE id = ?",
                        (self.now_iso(), r["id"]))
                    count += 1
                self._activity(conn, r["user_id"], "apikey.revoke",
                               target_type="api_key", target_id=r["id"],
                               summary="revoked api key %s" % r["name"],
                               metadata={"prefix": r["key_prefix"]})
            return count if (prefix or name) else 0

    def _api_key_row(self, conn, token: str):
        return conn.execute(
            "SELECT * FROM api_keys WHERE key_hash = ?",
            (hash_token(token),)).fetchone()

    def authenticate_api_key(self, token: str) -> Optional[Dict[str, Any]]:
        if not isinstance(token, str) or not token.startswith("inq_"):
            return None
        with self.db.transaction() as conn:
            row = self._api_key_row(conn, token)
            prefix = token[:12]
            if row is None:
                self._activity(conn, None, "apikey.use_failed",
                               target_type="api_key", target_id=prefix,
                               summary="unknown api key",
                               metadata={"prefix": prefix})
                raise UnauthorizedError("api key is invalid")
            if row["revoked_at"] is not None:
                self._activity(conn, row["user_id"], "apikey.use_failed",
                               target_type="api_key", target_id=row["id"],
                               summary="revoked api key used",
                               metadata={"prefix": row["key_prefix"]})
                raise UnauthorizedError("api key is revoked")
            if row["expires_at"] is not None and row["expires_at"] <= self.now_iso():
                self._activity(conn, row["user_id"], "apikey.use_failed",
                               target_type="api_key", target_id=row["id"],
                               summary="expired api key used",
                               metadata={"prefix": row["key_prefix"]})
                raise UnauthorizedError("api key has expired")
            user = self._user_row(conn, row["user_id"])
            if user is None or not user["is_active"]:
                raise UnauthorizedError("account is inactive")
            conn.execute("UPDATE api_keys SET last_used_at = ? WHERE id = ?",
                         (self.now_iso(), row["id"]))
            data = dict(user)
            data["_session_id"] = None
            data["_api_key_id"] = row["id"]
            data["_api_key_scope"] = row["scope"]
            return data

    def revoke_session(self, actor_id: Optional[str], session_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            row = conn.execute(
                "SELECT * FROM sessions WHERE id = ? AND user_id = ?",
                (session_id, actor["id"]),
            ).fetchone()
            if row is None:
                raise NotFoundError("session not found")
            if row["revoked_at"] is None:
                conn.execute("UPDATE sessions SET revoked_at = ? WHERE id = ?",
                             (self.now_iso(), row["id"]))
            return {"revoked": True, "session_id": row["id"]}

    def update_email(self, actor_id: Optional[str], new_email: str,
                     current_password: str) -> Dict[str, Any]:
        new_email = validate_email(new_email)
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            if not verify_password(current_password, actor["password_salt"],
                                   actor["password_hash"],
                                   actor["password_iterations"]):
                raise UnauthorizedError("current password is incorrect")
            existing = conn.execute(
                "SELECT id FROM users WHERE email = ? COLLATE NOCASE AND id != ?",
                (new_email, actor["id"])).fetchone()
            if existing is not None:
                raise ConflictError("email is already registered")
            conn.execute("UPDATE users SET email = ?, updated_at = ? WHERE id = ?",
                         (new_email, self.now_iso(), actor["id"]))
            self._activity(conn, actor["id"], "profile.email_changed",
                           target_type="user", target_id=actor["id"],
                           summary="changed email")
            row = self._user_row(conn, actor["id"])
            return {"user": public_user(row)}

    def update_profile(self, actor_id: Optional[str],
                       display_name: Optional[str] = None,
                       bio: Optional[str] = None) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            updates = []
            params = []
            if display_name is not None:
                updates.append("display_name = ?")
                params.append(clean_text(display_name, "display_name", max_length=80))
            if bio is not None:
                updates.append("bio = ?")
                params.append(clean_text(bio, "bio", max_length=500, allow_empty=True))
            if not updates:
                raise ValidationError("no profile fields supplied")
            updates.append("updated_at = ?")
            params.append(self.now_iso())
            params.append(actor["id"])
            conn.execute("UPDATE users SET " + ", ".join(updates) + " WHERE id = ?",
                         params)
            row = self._user_row(conn, actor["id"])
            return {"user": public_user(row)}

    def change_password(self, actor_id: Optional[str], current_password: str,
                        new_password: str) -> Dict[str, Any]:
        if not isinstance(current_password, str):
            raise ValidationError("current_password must be a string")
        new_password = validate_password(new_password)
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            if not verify_password(current_password, actor["password_salt"],
                                   actor["password_hash"],
                                   actor["password_iterations"]):
                raise UnauthorizedError("current password is incorrect")
            salt, digest, iterations = hash_password(
                new_password, iterations=self.password_iterations)
            conn.execute(
                "UPDATE users SET password_hash = ?, password_salt = ?, "
                "password_iterations = ?, updated_at = ? WHERE id = ?",
                (digest, salt, iterations, self.now_iso(), actor["id"]),
            )
            now = self.now_iso()
            cursor = conn.execute(
                "UPDATE sessions SET revoked_at = ? "
                "WHERE user_id = ? AND revoked_at IS NULL",
                (now, actor["id"]),
            )
            self._activity(conn, actor["id"], "auth.password_changed",
                           target_type="user", target_id=actor["id"],
                           summary="changed password and revoked sessions")
            return {"password_changed": True,
                    "sessions_revoked": cursor.rowcount}

    def get_user_profile(self, username: str,
                         actor_id: Optional[str] = None) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE username = ? COLLATE NOCASE",
                (username,),
            ).fetchone()
            if row is None or not row["is_active"]:
                raise NotFoundError("user not found")
            profile = public_user(row)
            projects = conn.execute(
                "SELECT id, slug, name, description, category, tags_json, created_at, updated_at "
                "FROM projects WHERE owner_id = ? AND visibility = 'public' "
                "AND status = 'active' ORDER BY updated_at DESC LIMIT 50",
                (row["id"],),
            ).fetchall()
            profile["public_projects"] = [
                {
                    "id": p["id"], "slug": p["slug"], "name": p["name"],
                    "description": p["description"], "category": p["category"],
                    "tags": self._json_load(p["tags_json"], []),
                    "created_at": p["created_at"], "updated_at": p["updated_at"],
                }
                for p in projects
            ]
            profile["is_self"] = bool(actor_id and actor_id == row["id"])
            if profile["is_self"]:
                profile["email"] = row["email"]
            return profile
