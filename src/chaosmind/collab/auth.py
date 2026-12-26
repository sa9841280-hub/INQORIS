"""User accounts, authentication, sessions and profiles."""

from __future__ import annotations

import hashlib
import logging
import os
import sqlite3
import time
from typing import Any, Dict, Optional

from .errors import ConflictError, NotFoundError, PlatformError, UnauthorizedError, ValidationError
from .security import (
    clean_text,
    generate_id,
    generate_token,
    hash_password,
    hash_token,
    public_user,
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
            return {
                "user": public_user(row),
                "token": session["token"],
                "session_id": session["session_id"],
                "expires_at": session["expires_at"],
            }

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
            AUTH_LOGGER.warning("login lockout read failed: %s", exc)
            return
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
            self._check_login_lock(conn, account_key, now, lockout_seconds)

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
