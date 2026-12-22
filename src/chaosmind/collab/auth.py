"""User accounts, authentication, sessions and profiles."""

from __future__ import annotations

from typing import Any, Dict, Optional

from .errors import ConflictError, NotFoundError, UnauthorizedError, ValidationError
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

    def login(self, identifier: str, password: str) -> Dict[str, Any]:
        if not isinstance(identifier, str) or not isinstance(password, str):
            raise UnauthorizedError("invalid credentials")
        identifier = identifier.strip()
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE username = ? COLLATE NOCASE OR email = ? COLLATE NOCASE",
                (identifier, identifier.lower()),
            ).fetchone()
            if row is None:
                # Perform comparable hashing work for unknown accounts.
                hash_password(password, iterations=self.password_iterations)
                raise UnauthorizedError("invalid credentials")
            ok = verify_password(password, row["password_salt"],
                                 row["password_hash"], row["password_iterations"])
            if not ok or not row["is_active"]:
                raise UnauthorizedError("invalid credentials")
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
