"""Shared database, permission and audit helpers for platform services."""

from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

from .db import Database
from .errors import (
    ForbiddenError,
    NotFoundError,
    UnauthorizedError,
    ValidationError,
)
from .security import (
    DEFAULT_PASSWORD_ITERATIONS,
    MAX_METADATA_BYTES,
    generate_id,
    public_user,
)
from .storage import LocalStorage, Storage
from .jobs import BackgroundJobManager

ROLE_RANK = {"viewer": 1, "contributor": 2, "admin": 3, "owner": 4}
MENTION_RE = re.compile(r"@([A-Za-z0-9_-]{3,32})")


def _max_role(first: Optional[str], second: Optional[str]) -> Optional[str]:
    if first is None:
        return second
    if second is None:
        return first
    return first if ROLE_RANK.get(first, 0) >= ROLE_RANK.get(second, 0) else second


class PlatformBase:
    """Core state and helpers shared by all platform mixins."""

    def __init__(self, db_path: str = "chaosmind_platform.db",
                 storage_dir: Optional[str] = None,
                 storage: Optional[Storage] = None,
                 clock: Optional[Callable[[], float]] = None,
                 session_ttl_seconds: int = 86400,
                 invitation_ttl_seconds: int = 7 * 86400,
                 max_upload_bytes: int = 5_000_000,
                 password_iterations: int = DEFAULT_PASSWORD_ITERATIONS,
                 database_url: Optional[str] = None,
                 db_backend: Optional[str] = None,
                 storage_backend: Optional[str] = None,
                 storage_config: Optional[Dict[str, Any]] = None):
        if db_backend or database_url:
            from .db_config import DatabaseConfig, create_database
            cfg = DatabaseConfig(
                backend=(db_backend or "sqlite"),
                sqlite_path=str(db_path),
                database_url=database_url,
            )
            self.db = create_database(cfg)
        else:
            self.db = Database(db_path)
        if storage is not None:
            self.storage = storage
        elif storage_backend:
            from .storage import create_storage
            self.storage = create_storage(storage_backend, storage_dir=storage_dir,
                                         **(storage_config or {}))
        else:
            if storage_dir is None:
                if str(db_path) == ":memory:":
                    storage_dir = tempfile.mkdtemp(prefix="chaosmind_uploads_")
                else:
                    storage_dir = os.path.join(
                        os.path.dirname(os.path.abspath(str(db_path))) or ".",
                        "uploads")
            self.storage = LocalStorage(storage_dir)
        db_path_value = str(getattr(self.db, "path", "") or "")
        if db_path_value and db_path_value != ":memory:":
            self.data_dir = os.path.dirname(os.path.abspath(db_path_value)) or "."
        else:
            self.data_dir = (getattr(self.storage, "root", None)
                             or tempfile.gettempdir())
        from .agent_schema import ensure_agent_schema
        ensure_agent_schema(self.db)
        try:
            from .extension_schema import ensure_extension_schema
            ensure_extension_schema(self.db)
            cleanup = getattr(self, "cleanup_stale_quota_leases", None)
            if callable(cleanup):
                cleanup()
        except Exception:  # noqa: BLE001
            pass
        self._clock = clock or (lambda: datetime.now(timezone.utc).timestamp())
        self.jobs = BackgroundJobManager(self.db, self._clock, worker_count=0)
        self.jobs.register("noop", lambda payload, job_id: {"ok": True})
        self.jobs.register("report_generate", lambda payload, job_id: {"report": "generated"})
        self.session_ttl_seconds = int(session_ttl_seconds)
        self.invitation_ttl_seconds = int(invitation_ttl_seconds)
        self.max_upload_bytes = int(max_upload_bytes)
        self.password_iterations = int(password_iterations)

    # ------------------------------------------------------------------
    # Time and IDs
    # ------------------------------------------------------------------
    def clock(self) -> float:
        return float(self._clock())

    def now_iso(self) -> str:
        return datetime.fromtimestamp(self.clock(), timezone.utc).isoformat()

    def iso_after(self, seconds: int) -> str:
        return datetime.fromtimestamp(self.clock() + seconds, timezone.utc).isoformat()

    @staticmethod
    def new_id() -> str:
        return generate_id()

    def close(self) -> None:
        try:
            self.jobs.stop()
        except Exception:
            pass
        self.db.close()

    def submit_job(self, actor_id, job_type, payload=None,
                   dedupe_key=None, timeout_seconds=None,
                   max_attempts=None, idempotency_key=None):
        return self.jobs.submit(actor_id, job_type, payload,
                               dedupe_key=dedupe_key,
                               timeout_seconds=timeout_seconds,
                               max_attempts=max_attempts,
                               idempotency_key=idempotency_key)

    def get_job(self, actor_id, job_id):
        return self.jobs.get(job_id, actor_id)

    def list_jobs(self, actor_id):
        return self.jobs.list_jobs(actor_id)

    def cancel_job(self, actor_id, job_id):
        return self.jobs.cancel(job_id, actor_id)

    # ------------------------------------------------------------------
    # Public serializers
    # ------------------------------------------------------------------
    @staticmethod
    def public_user(row: Any) -> Dict[str, Any]:
        return public_user(row)

    def _user_row(self, conn: Any, user_id: str) -> Optional[Any]:
        return conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()

    def _require_actor(self, conn: Any, actor_id: Optional[str]) -> Any:
        if not actor_id:
            raise UnauthorizedError("authentication is required")
        row = self._user_row(conn, actor_id)
        if row is None or not row["is_active"]:
            raise UnauthorizedError("authentication is required")
        return row

    def _user_brief(self, conn: Any, user_id: Optional[str]) -> Optional[Dict[str, Any]]:
        if not user_id:
            return None
        row = self._user_row(conn, user_id)
        if row is None:
            return {"id": user_id, "username": "unknown", "display_name": "Unknown"}
        return {"id": row["id"], "username": row["username"],
                "display_name": row["display_name"]}

    # ------------------------------------------------------------------
    # Membership and role lookups
    # ------------------------------------------------------------------
    def _org_role(self, conn: Any, org_id: Optional[str],
                  user_id: Optional[str]) -> Optional[str]:
        if not org_id or not user_id:
            return None
        row = conn.execute(
            "SELECT role FROM organization_members WHERE org_id = ? AND user_id = ?",
            (org_id, user_id),
        ).fetchone()
        if row is not None:
            return row["role"]
        org = conn.execute("SELECT owner_id FROM organizations WHERE id = ?",
                           (org_id,)).fetchone()
        if org is not None and org["owner_id"] == user_id:
            return "owner"
        return None

    def _team_role(self, conn: Any, team_id: Optional[str],
                   user_id: Optional[str]) -> Optional[str]:
        if not team_id or not user_id:
            return None
        row = conn.execute(
            "SELECT role FROM team_members WHERE team_id = ? AND user_id = ?",
            (team_id, user_id),
        ).fetchone()
        if row is not None:
            return row["role"]
        team = conn.execute("SELECT owner_id FROM teams WHERE id = ?",
                            (team_id,)).fetchone()
        if team is not None and team["owner_id"] == user_id:
            return "owner"
        return None

    def _project_member_role(self, conn: Any, project_id: str,
                             user_id: Optional[str]) -> Optional[str]:
        if not user_id:
            return None
        row = conn.execute(
            "SELECT role FROM project_members WHERE project_id = ? AND user_id = ?",
            (project_id, user_id),
        ).fetchone()
        return row["role"] if row is not None else None

    def _project_role(self, conn: Any, project: Any,
                      user_id: Optional[str]) -> Optional[str]:
        """Effective project role from explicit, organization and team membership."""
        if not user_id:
            return None
        if project["owner_id"] == user_id:
            return "owner"
        role = self._project_member_role(conn, project["id"], user_id)
        org_role = self._org_role(conn, project["org_id"], user_id)
        if org_role in ("owner", "admin"):
            role = _max_role(role, "admin")
        team_role = self._team_role(conn, project["team_id"], user_id)
        if team_role in ("owner", "admin"):
            role = _max_role(role, "admin")
        if role is None:
            if project["visibility"] == "organization" and org_role:
                role = "viewer"
            elif (project["visibility"] == "team" and team_role):
                role = "viewer"
        return role

    def _can_view_project(self, conn: Any, project: Any,
                          user_id: Optional[str]) -> bool:
        role = self._project_role(conn, project, user_id)
        if role is not None:
            return True
        if project["status"] != "active":
            return False
        return project["visibility"] == "public"

    def _org_row(self, conn: Any, reference: str) -> Optional[Any]:
        row = conn.execute(
            "SELECT * FROM organizations WHERE id = ? OR slug = ? COLLATE NOCASE",
            (reference, reference),
        ).fetchone()
        return row

    def _team_row(self, conn: Any, reference: str) -> Optional[Any]:
        row = conn.execute("SELECT * FROM teams WHERE id = ?", (reference,)).fetchone()
        return row

    def _project_row(self, conn: Any, reference: str) -> Optional[Any]:
        row = conn.execute(
            "SELECT * FROM projects WHERE id = ? OR slug = ? COLLATE NOCASE",
            (reference, reference),
        ).fetchone()
        return row

    def _require_project_view(self, conn: Any, reference: str,
                              user_id: Optional[str]) -> Any:
        project = self._project_row(conn, reference)
        if project is None or not self._can_view_project(conn, project, user_id):
            raise NotFoundError("project not found")
        return project

    def _require_project_role(self, conn: Any, reference: str,
                              user_id: Optional[str],
                              minimum: str = "viewer") -> Any:
        self._require_actor(conn, user_id)
        project = self._project_row(conn, reference)
        if project is None:
            raise NotFoundError("project not found")
        role = self._project_role(conn, project, user_id)
        if role is None:
            if not self._can_view_project(conn, project, user_id):
                raise NotFoundError("project not found")
            raise ForbiddenError("insufficient project permission")
        if ROLE_RANK.get(role, 0) < ROLE_RANK[minimum]:
            raise ForbiddenError("insufficient project permission")
        return project

    def project_access(self, conn: Any, project: Any,
                       user_id: Optional[str]) -> Dict[str, Any]:
        role = self._project_role(conn, project, user_id)
        can_view = self._can_view_project(conn, project, user_id)
        rank = ROLE_RANK.get(role or "", 0)
        return {
            "role": role,
            "can_view": can_view,
            "can_contribute": rank >= ROLE_RANK["contributor"],
            "can_manage": rank >= ROLE_RANK["admin"],
            "can_own": rank >= ROLE_RANK["owner"],
            "can_archive": rank >= ROLE_RANK["admin"],
        }

    def _require_org_role(self, conn: Any, org_reference: str,
                          user_id: Optional[str], minimum: str) -> Any:
        actor = self._require_actor(conn, user_id)
        org = self._org_row(conn, org_reference)
        if org is None:
            raise NotFoundError("organization not found")
        role = self._org_role(conn, org["id"], actor["id"])
        if role is None:
            raise NotFoundError("organization not found")
        if ROLE_RANK.get(role, 0) < ROLE_RANK[minimum]:
            raise ForbiddenError("insufficient organization permission")
        org_dict = dict(org)
        org_dict["_role"] = role
        return org_dict

    def _require_team_role(self, conn: Any, team_id: str,
                           user_id: Optional[str], minimum: str) -> Tuple[Any, str]:
        actor = self._require_actor(conn, user_id)
        team = self._team_row(conn, team_id)
        if team is None:
            raise NotFoundError("team not found")
        org_role = self._org_role(conn, team["org_id"], actor["id"])
        team_role = self._team_role(conn, team["id"], actor["id"])
        effective = None
        if org_role == "owner":
            effective = "owner"
        elif org_role == "admin":
            effective = "admin"
        elif team_role:
            effective = team_role
        elif org_role:
            effective = "viewer"
        if effective is None:
            raise NotFoundError("team not found")
        if ROLE_RANK.get(effective, 0) < ROLE_RANK[minimum]:
            raise ForbiddenError("insufficient team permission")
        return team, effective

    # ------------------------------------------------------------------
    # Audit, activity and notifications
    # ------------------------------------------------------------------
    def _activity(self, conn: Any, actor_id: Optional[str], action: str, *,
                  project_id: Optional[str] = None,
                  org_id: Optional[str] = None,
                  target_type: str = "", target_id: str = "",
                  summary: str = "",
                  metadata: Optional[Dict[str, Any]] = None) -> None:
        conn.execute(
            "INSERT INTO activity_events(id, project_id, org_id, actor_id, action, "
            "target_type, target_id, summary, metadata_json, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (self.new_id(), project_id, org_id, actor_id, action,
             target_type, target_id, summary[:500],
             json.dumps(metadata or {}, sort_keys=True, default=str), self.now_iso()),
        )

    def _notify(self, conn: Any, user_id: Optional[str], actor_id: Optional[str],
                kind: str, message: str, *, project_id: Optional[str] = None,
                link: str = "") -> None:
        if not user_id or user_id == actor_id:
            return
        user = self._user_row(conn, user_id)
        if user is None or not user["is_active"]:
            return
        conn.execute(
            "INSERT INTO notifications(id, user_id, project_id, actor_id, kind, "
            "message, link, read_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?)",
            (self.new_id(), user_id, project_id, actor_id, kind,
             message[:500], link, self.now_iso()),
        )

    def _notify_mentions(self, conn: Any, project: Any, actor_id: str,
                         body: str, link: str) -> None:
        usernames = sorted(set(MENTION_RE.findall(body or "")))
        for username in usernames:
            row = conn.execute(
                "SELECT id FROM users WHERE username = ? COLLATE NOCASE",
                (username,),
            ).fetchone()
            if row is None or row["id"] == actor_id:
                continue
            if not self._can_view_project(conn, project, row["id"]):
                continue
            self._notify(
                conn, row["id"], actor_id, "mention",
                "@" + username + " mentioned you in a project discussion",
                project_id=project["id"], link=link,
            )

    # ------------------------------------------------------------------
    # Validation helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _metadata_json(metadata: Any) -> str:
        if metadata is None:
            metadata = {}
        if not isinstance(metadata, dict):
            raise ValidationError("metadata must be a JSON object")
        try:
            encoded = json.dumps(metadata, sort_keys=True, default=str)
        except (TypeError, ValueError) as exc:
            raise ValidationError("metadata is not JSON serializable") from exc
        if len(encoded.encode("utf-8")) > MAX_METADATA_BYTES:
            raise ValidationError("metadata is too large")
        return encoded

    @staticmethod
    def _tags(value: Any) -> List[str]:
        if value is None:
            return []
        if isinstance(value, str):
            value = [part.strip() for part in value.split(",")]
        if not isinstance(value, list):
            raise ValidationError("tags must be a list of strings")
        cleaned: List[str] = []
        for item in value:
            if not isinstance(item, str):
                raise ValidationError("tags must be strings")
            tag = item.strip().lower()
            if not tag:
                continue
            if len(tag) > 32 or not re.match(r"^[a-z0-9_-]+$", tag):
                raise ValidationError("tag format is invalid: " + tag[:32])
            if tag not in cleaned:
                cleaned.append(tag)
            if len(cleaned) >= 20:
                break
        return cleaned

    @staticmethod
    def _json_load(text: Any, default: Any) -> Any:
        try:
            return json.loads(text) if text else default
        except (TypeError, ValueError):
            return default

    def _unique_slug(self, conn: Any, table: str, base_slug: str,
                     scope_column: Optional[str] = None,
                     scope_value: Optional[str] = None) -> str:
        base = base_slug[:50].strip("-") or "item"
        candidate = base
        counter = 2
        while True:
            if scope_column:
                row = conn.execute(
                    "SELECT 1 FROM %s WHERE %s = ? AND slug = ? COLLATE NOCASE"
                    % (table, scope_column),
                    (scope_value, candidate),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT 1 FROM %s WHERE slug = ? COLLATE NOCASE" % table,
                    (candidate,),
                ).fetchone()
            if row is None:
                return candidate
            candidate = "%s-%d" % (base, counter)
            counter += 1
