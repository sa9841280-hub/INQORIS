from .security import verify_password as _verify_password
from .. import __version__ as _APP_VERSION
import os
def _ensure_prefs(self, conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS user_preferences (
        user_id TEXT NOT NULL,
        key TEXT NOT NULL,
        value TEXT,
        updated_at TEXT NOT NULL,
        PRIMARY KEY (user_id, key)
    )""")


def _prefs_get(self, conn, user_id, key, default=None):
    _ensure_prefs(self, conn)
    row = conn.execute("SELECT value FROM user_preferences WHERE user_id = ? AND key = ?",
                       (user_id, key)).fetchone()
    return row["value"] if row else default


def _prefs_set(self, conn, user_id, key, value):
    _ensure_prefs(self, conn)
    now = self.service.now_iso()
    conn.execute("""INSERT INTO user_preferences (user_id, key, value, updated_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT (user_id, key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at""",
                 (user_id, key, value, now))



def _h_settings_get(self, ctx):
    actor_id = ctx["actor_id"]
    with self.service.db.transaction() as conn:
        user = self.service._user_row(conn, actor_id)
        if user is None:
            return 404, {"error": {"code": "not_found", "message": "user not found"}}
        _ensure_prefs(self, conn)
        keys = self.service.list_api_keys_for_actor(actor_id)
        try:
            sessions = self.service.list_sessions(actor_id)["sessions"]
        except Exception:
            sessions = []
        orgs = conn.execute("SELECT id, name FROM organizations WHERE owner_id = ?", (actor_id,)).fetchall()
        members = []
        for o in orgs:
            # organization_members has no surrogate id: its key is (org_id, user_id).
            # Use user_id as the stable member id the remove route expects.
            rows = conn.execute(
                "SELECT om.user_id AS id, om.user_id, u.username, u.email, om.role "
                "FROM organization_members om JOIN users u ON u.id = om.user_id "
                "WHERE om.org_id = ? ORDER BY om.joined_at ASC",
                (o["id"],)).fetchall()
            for r in rows:
                members.append({"id": r["id"], "user_id": r["user_id"], "username": r["username"], "email": r["email"], "role": r["role"], "organization": o["name"]})
        prefs = {}
        for r in conn.execute("SELECT key, value FROM user_preferences WHERE user_id = ?", (actor_id,)).fetchall():
            prefs[r["key"]] = r["value"]
        plan = {"name": "Free", "operations_limit": 50, "seats_limit": 5, "api_keys_limit": 5}
        op_used = conn.execute("SELECT COUNT(*) AS n FROM workflow_executions we JOIN projects p ON p.id = we.project_id WHERE p.owner_id = ?", (actor_id,)).fetchone()["n"]
        default_storage = os.path.dirname(str(getattr(self.service.db, "path", ""))) if getattr(self.service.db, "path", None) else ""
        storage = prefs.get("storage_location") or default_storage
        raw_conc = prefs.get("worker_concurrency")
        try:
            worker_concurrency = max(1, min(4, int(raw_conc))) if raw_conc not in (None, "") else 1
        except (TypeError, ValueError):
            worker_concurrency = 1
        mfa_active = False
        try:
            mfa_row = conn.execute("SELECT secret, activated_at FROM user_mfa WHERE user_id = ?", (actor_id,)).fetchone()
            mfa_active = bool(mfa_row and mfa_row["secret"] and mfa_row["activated_at"])
        except Exception:
            mfa_active = False
        return 200, {
            "user": {"id": user["id"], "username": user["username"], "email": user["email"], "display_name": user["display_name"]},
            "preferences": prefs,
            "api_keys": keys,
            "sessions": sessions,
            "members": members,
            "plan": plan,
            "usage": {"operations": op_used, "api_keys": len(keys), "seats": len(members)},
            "storage_location": storage,
            "storage_location_default": default_storage,
            "worker_concurrency": worker_concurrency,
            "app_version": _APP_VERSION,
            "two_factor_enabled": bool(mfa_active or prefs.get("two_factor") == "1"),
        }


def _h_settings_profile(self, ctx):
    body = ctx.get("data") or ctx.get("body") or {}
    actor_id = ctx["actor_id"]
    current_password = body.get("current_password")
    display_name = body.get("display_name")
    email = body.get("email")
    if current_password is None:
        return 400, {"error": {"code": "validation_error", "message": "current_password is required"}}
    # Verify the supplied password for every profile change, before any write or
    # activity row. A display-name-only save must not accept an unchecked password.
    with self.service.db.transaction() as conn:
        actor = self.service._require_actor(conn, actor_id)
        if not _verify_password(current_password, actor["password_salt"], actor["password_hash"], actor["password_iterations"]):
            return 403, {"error": {"code": "unauthorized", "message": "current password is incorrect"}}
    try:
        if display_name is not None:
            self.service.update_profile(actor_id, display_name=display_name)
            with self.service.db.transaction() as conn:
                self.service._activity(conn, actor_id, "profile.updated", target_type="user", target_id=actor_id, summary="updated display name")
        if email is not None and email != "":
            self.service.update_email(actor_id, email, current_password)
    except Exception as e:
        return 400, {"error": {"code": "validation_error", "message": str(e)}}
    with self.service.db.transaction() as conn:
        user = self.service._user_row(conn, actor_id)
    return 200, {"user": {"id": user["id"], "username": user["username"], "email": user["email"], "display_name": user["display_name"]}}


def _h_settings_password(self, ctx):
    body = ctx.get("data") or ctx.get("body") or {}
    actor_id = ctx["actor_id"]
    current = body.get("current_password")
    new = body.get("new_password")
    if not current or not new:
        return 400, {"error": {"code": "validation_error", "message": "current_password and new_password are required"}}
    with self.service.db.transaction() as conn:
        actor = self.service._require_actor(conn, actor_id)
        if not _verify_password(current, actor["password_salt"], actor["password_hash"], actor["password_iterations"]):
            return 403, {"error": {"code": "unauthorized", "message": "current password is incorrect"}}
    try:
        res = self.service.change_password(actor_id, current, new)
    except Exception as e:
        return 400, {"error": {"code": "validation_error", "message": str(e)}}
    with self.service.db.transaction() as conn:
        self.service._activity(conn, actor_id, "security.password_changed", target_type="user", target_id=actor_id, summary="changed password")
    return 200, res


def _h_settings_two_factor(self, ctx):
    body = ctx.get("data") or ctx.get("body") or {}
    actor_id = ctx["actor_id"]
    current = body.get("current_password")
    enable = bool(body.get("enable"))
    if not current:
        return 400, {"error": {"code": "validation_error", "message": "current_password is required"}}
    with self.service.db.transaction() as conn:
        actor = self.service._require_actor(conn, actor_id)
        if not _verify_password(current, actor["password_salt"], actor["password_hash"], actor["password_iterations"]):
            return 403, {"error": {"code": "unauthorized", "message": "current password is incorrect"}}
        _prefs_set(self, conn, actor_id, "two_factor", "1" if enable else "0")
        self.service._activity(conn, actor_id, "security.two_factor_" + ("enabled" if enable else "disabled"), target_type="user", target_id=actor_id, summary="toggled two-factor")
    return 200, {"two_factor_enabled": enable}


def _h_settings_api_key_create(self, ctx):
    body = ctx.get("data") or ctx.get("body") or {}
    actor_id = ctx["actor_id"]
    current = body.get("current_password")
    name = body.get("name")
    if not current or not name:
        return 400, {"error": {"code": "validation_error", "message": "current_password and name are required"}}
    with self.service.db.transaction() as conn:
        actor = self.service._require_actor(conn, actor_id)
        if not _verify_password(current, actor["password_salt"], actor["password_hash"], actor["password_iterations"]):
            return 403, {"error": {"code": "unauthorized", "message": "current password is incorrect"}}
        existing = conn.execute("SELECT id FROM api_keys WHERE user_id = ? AND name = ?", (actor_id, name)).fetchone()
        if existing is not None:
            return 400, {"error": {"code": "validation_error", "message": "api key name already used"}}
    try:
        res = self.service.create_api_key_for_actor(actor_id, name)
    except Exception as e:
        return 400, {"error": {"code": "validation_error", "message": str(e)}}
    with self.service.db.transaction() as conn:
        self.service._activity(conn, actor_id, "apikey.created", target_type="api_key", target_id=res.get("prefix"), summary="created api key " + name)
    return 200, res


def _h_settings_api_key_revoke(self, ctx):
    body = ctx.get("data") or ctx.get("body") or {}
    actor_id = ctx["actor_id"]
    current = body.get("current_password")
    prefix = (ctx.get("params") or {}).get("prefix")
    if not current:
        return 400, {"error": {"code": "validation_error", "message": "current_password is required"}}
    with self.service.db.transaction() as conn:
        actor = self.service._require_actor(conn, actor_id)
        if not _verify_password(current, actor["password_salt"], actor["password_hash"], actor["password_iterations"]):
            return 403, {"error": {"code": "unauthorized", "message": "current password is incorrect"}}
    try:
        count = self.service.revoke_api_key_for_actor(actor_id, prefix)
    except Exception as e:
        return 400, {"error": {"code": "validation_error", "message": str(e)}}
    with self.service.db.transaction() as conn:
        self.service._activity(conn, actor_id, "apikey.revoked", target_type="api_key", target_id=prefix, summary="revoked api key")
    return 200, {"revoked": count}


def _h_settings_member_remove(self, ctx):
    body = ctx.get("data") or ctx.get("body") or {}
    actor_id = ctx["actor_id"]
    current = body.get("current_password")
    member_id = (ctx.get("params") or {}).get("member")
    if not current:
        return 400, {"error": {"code": "validation_error", "message": "current_password is required"}}
    with self.service.db.transaction() as conn:
        actor = self.service._require_actor(conn, actor_id)
        if not _verify_password(current, actor["password_salt"], actor["password_hash"], actor["password_iterations"]):
            return 403, {"error": {"code": "unauthorized", "message": "current password is incorrect"}}
        row = conn.execute("SELECT om.org_id, om.user_id, o.owner_id FROM organization_members om JOIN organizations o ON o.id = om.org_id WHERE om.user_id = ?", (member_id,)).fetchone()
        if row is None:
            return 404, {"error": {"code": "not_found", "message": "member not found"}}
        if row["owner_id"] != actor_id:
            return 403, {"error": {"code": "forbidden", "message": "not allowed"}}
        conn.execute("DELETE FROM organization_members WHERE org_id = ? AND user_id = ?", (row["org_id"], member_id,))
        self.service._activity(conn, actor_id, "member.removed", target_type="member", target_id=member_id, summary="removed member")
    return 200, {"removed": True}


def _h_settings_data_location(self, ctx):
    body = ctx.get("data") or ctx.get("body") or {}
    actor_id = ctx["actor_id"]
    current = body.get("current_password")
    path = body.get("path")
    if not current or not path:
        return 400, {"error": {"code": "validation_error", "message": "current_password and path are required"}}
    with self.service.db.transaction() as conn:
        actor = self.service._require_actor(conn, actor_id)
        if not _verify_password(current, actor["password_salt"], actor["password_hash"], actor["password_iterations"]):
            return 403, {"error": {"code": "unauthorized", "message": "current password is incorrect"}}
        _prefs_set(self, conn, actor_id, "storage_location", path)
        self.service._activity(conn, actor_id, "data.location_changed", target_type="user", target_id=actor_id, summary="changed storage location")
    return 200, {"storage_location": path}


def _h_settings_appearance(self, ctx):
    body = ctx.get("data") or ctx.get("body") or {}
    actor_id = ctx["actor_id"]
    updates = {}
    if "theme" in body:
        theme = body.get("theme")
        if theme not in ("light", "dark", "system"):
            return 400, {"error": {"code": "validation_error", "message": "theme must be light, dark or system"}}
        updates["theme"] = theme
    if "text_size" in body:
        text_size = body.get("text_size")
        if text_size not in ("small", "standard", "large"):
            return 400, {"error": {"code": "validation_error", "message": "text_size must be small, standard or large"}}
        updates["text_size"] = text_size
    if "density" in body:
        density = body.get("density")
        if density not in ("comfortable", "compact"):
            return 400, {"error": {"code": "validation_error", "message": "density must be comfortable or compact"}}
        updates["density"] = density
    if "reduce_motion" in body:
        raw = body.get("reduce_motion")
        if isinstance(raw, bool):
            reduce_motion = "1" if raw else "0"
        elif raw in (1, "1", "true", "on"):
            reduce_motion = "1"
        elif raw in (0, "0", "false", "off"):
            reduce_motion = "0"
        else:
            return 400, {"error": {"code": "validation_error", "message": "reduce_motion must be on or off"}}
        updates["reduce_motion"] = reduce_motion
    if not updates:
        return 400, {"error": {"code": "validation_error", "message": "theme, text_size, density or reduce_motion is required"}}
    with self.service.db.transaction() as conn:
        for key in ("theme", "text_size", "density", "reduce_motion"):
            if key in updates:
                _prefs_set(self, conn, actor_id, key, updates[key])
        if "theme" in updates:
            self.service._activity(conn, actor_id, "appearance.theme_changed", target_type="user", target_id=actor_id, summary="changed theme to " + updates["theme"])
        else:
            self.service._activity(conn, actor_id, "appearance.preferences_changed", target_type="user", target_id=actor_id, summary="updated appearance preferences")
    return 200, {
        "theme": updates.get("theme"),
        "text_size": updates.get("text_size"),
        "density": updates.get("density"),
        "reduce_motion": (updates.get("reduce_motion") == "1") if "reduce_motion" in updates else None,
    }


def _h_settings_export(self, ctx):
    actor_id = ctx["actor_id"]
    with self.service.db.transaction() as conn:
        user = self.service._user_row(conn, actor_id)
        projects = conn.execute("SELECT id, name, slug FROM projects WHERE owner_id = ?", (actor_id,)).fetchall()
        return 200, {"user": {"id": user["id"], "username": user["username"], "email": user["email"]},
                     "projects": [dict(p) for p in projects]}


def _h_settings_concurrency(self, ctx):
    body = ctx.get("data") or ctx.get("body") or {}
    actor_id = ctx["actor_id"]
    current = body.get("current_password")
    value = body.get("value")
    if current is None:
        return 400, {"error": {"code": "validation_error", "message": "current_password is required"}}
    try:
        value = int(value)
    except (TypeError, ValueError):
        return 400, {"error": {"code": "validation_error", "message": "value must be an integer"}}
    if value < 1 or value > 4:
        return 400, {"error": {"code": "validation_error", "message": "value must be between 1 and 4"}}
    with self.service.db.transaction() as conn:
        actor = self.service._require_actor(conn, actor_id)
        if not _verify_password(current, actor["password_salt"], actor["password_hash"], actor["password_iterations"]):
            return 403, {"error": {"code": "unauthorized", "message": "current password is incorrect"}}
        _prefs_set(self, conn, actor_id, "worker_concurrency", str(value))
        self.service._activity(conn, actor_id, "settings.concurrency_changed", target_type="user", target_id=actor_id, summary="set concurrency to " + str(value))
    return 200, {"worker_concurrency": value}
