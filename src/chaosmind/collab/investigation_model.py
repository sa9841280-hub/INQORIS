"""Service methods for the Phase 13 investigation model."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

from .base import ROLE_RANK
from .errors import ForbiddenError, NotFoundError, ValidationError
from .security import clean_text

# One place for the lifecycle states. "archived" is reachable only by archive
# or by the restore transition. "cancelled" is new in Phase 14.
LIFECYCLE_STATES = ("draft", "active", "concluded", "cancelled", "archived")
INITIAL_LIFECYCLE_STATES = ("draft", "active", "concluded", "cancelled")

# status is kept for old API compatibility. It must never disagree with
# lifecycle_state.
LIFECYCLE_STATUS_MAP = {
    "draft": "pending",
    "active": "active",
    "concluded": "completed",
    "cancelled": "cancelled",
    "archived": "archived",
}

# Allowed transitions. Archived restore is handled separately because its
# target is the state the record had before it was archived.
LIFECYCLE_TRANSITIONS = {
    "draft": ("active", "cancelled", "archived"),
    "active": ("concluded", "cancelled", "archived"),
    "concluded": ("active", "archived"),
    "cancelled": ("active", "archived"),
    "archived": (),
}

LIFECYCLE_TRANSITION_MIN_ROLE = {
    ("draft", "active"): "contributor",
    ("active", "concluded"): "contributor",
    ("concluded", "active"): "admin",
    ("cancelled", "active"): "admin",
    ("draft", "cancelled"): "admin",
    ("active", "cancelled"): "admin",
    ("draft", "archived"): "admin",
    ("active", "archived"): "admin",
    ("concluded", "archived"): "admin",
    ("cancelled", "archived"): "admin",
}

# Transitions that need a reason of at least 3 non-space characters.
REASON_REQUIRED_KINDS = ("cancel", "reopen", "archive", "restore")


def lifecycle_status_pair(state: Any, status: Optional[str] = None) -> Tuple[str, str]:
    """Map lifecycle_state to status and assert that the pair agrees.

    Every writer of investigations.lifecycle_state or investigations.status
    calls this helper. When ``status`` is given, it must equal the mapped
    value or a ValidationError is raised.
    """
    if not isinstance(state, str) or state not in LIFECYCLE_STATES:
        raise ValidationError(
            "lifecycle_state must be one of: " + ", ".join(LIFECYCLE_STATES))
    expected = LIFECYCLE_STATUS_MAP[state]
    if status is not None and status != expected:
        raise ValidationError(
            "lifecycle_state %r requires status %r, got %r"
            % (state, expected, status))
    return state, expected


class InvestigationModelMixin:
    # ------------------------------------------------------------------
    # Row helpers
    # ------------------------------------------------------------------
    def _investigation_model_row(self, conn: Any,
                                 investigation_id: str) -> Any:
        return conn.execute(
            "SELECT * FROM investigations WHERE id = ?",
            (investigation_id,)).fetchone()

    def _investigation_model_dict(self, conn: Any,
                                  row: Any) -> Dict[str, Any]:
        objectives = self._json_load(row["objectives_json"], [])
        if not isinstance(objectives, list):
            objectives = []
        return {
            "id": row["id"],
            "project_id": row["project_id"],
            "initiator_id": row["initiator_id"],
            "title": row["title"],
            "question": row["question"],
            "domain": row["domain"] or "",
            "description": row["description"],
            "objectives": objectives,
            "lifecycle_state": row["lifecycle_state"],
            "status": row["status"],
            "archived_at": row["archived_at"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    @staticmethod
    def _model_objectives(value: Any) -> List[Any]:
        if value is None:
            return []
        if not isinstance(value, list):
            raise ValidationError("objectives must be a list")
        try:
            json.dumps(value)
        except (TypeError, ValueError):
            raise ValidationError("objectives must be JSON serializable")
        return list(value)

    @staticmethod
    def _model_lifecycle(value: Any) -> str:
        if not isinstance(value, str):
            raise ValidationError("lifecycle_state must be a string")
        if value == "archived":
            raise ValidationError(
                "lifecycle_state 'archived' is set only by the archive "
                "or transition method")
        if value not in INITIAL_LIFECYCLE_STATES:
            raise ValidationError(
                "lifecycle_state must be one of: " +
                ", ".join(INITIAL_LIFECYCLE_STATES))
        return value

    def _require_investigation_model_admin(self, conn: Any, row: Any,
                                           actor_id: Optional[str]) -> None:
        self._require_actor(conn, actor_id)
        if actor_id == row["initiator_id"]:
            return
        self._require_project_role(conn, row["project_id"], actor_id, "admin")

    def _investigation_record_role(self, conn: Any, row: Any,
                                   actor_id: Optional[str]) -> str:
        """Return the caller's effective role or raise a hidden/forbidden error."""
        role = self._investigation_effective_role(conn, row, actor_id)
        if role is None:
            project = self._project_row(conn, row["project_id"])
            if (project is not None
                    and self._can_view_project(conn, project, actor_id)):
                raise ForbiddenError("insufficient investigation permission")
            raise NotFoundError("investigation not found")
        return role

    def _archived_restore_target(self, conn: Any, investigation_id: str) -> str:
        row = conn.execute(
            "SELECT from_state FROM investigation_lifecycle_events "
            "WHERE investigation_id = ? AND to_state = 'archived' "
            "ORDER BY created_at DESC, rowid DESC LIMIT 1",
            (investigation_id,)).fetchone()
        if (row is None or row["from_state"] not in LIFECYCLE_STATES
                or row["from_state"] == "archived"):
            raise ValidationError(
                "cannot restore: the state before archiving is not recorded")
        return row["from_state"]

    @staticmethod
    def _lifecycle_transition_kind(from_state: str, to_state: str) -> str:
        if to_state == "archived":
            return "archive"
        if from_state == "archived":
            return "restore"
        if to_state == "cancelled":
            return "cancel"
        if from_state in ("concluded", "cancelled") and to_state == "active":
            return "reopen"
        return "progress"

    # ------------------------------------------------------------------
    # Public methods
    # ------------------------------------------------------------------
    def create_investigation_record(
            self, actor_id: Optional[str], project_reference: str,
            title: str, question: str,
            domain: Optional[str] = None,
            description: Optional[str] = None,
            objectives: Optional[List[Any]] = None,
            lifecycle_state: Optional[str] = None) -> Dict[str, Any]:
        title = clean_text(title, "title", max_length=200)
        question = clean_text(question, "question", max_length=2000)
        if domain is None:
            domain = ""
        domain = clean_text(domain, "domain", max_length=100, allow_empty=True)
        if description is not None:
            description = clean_text(
                description, "description", max_length=4000, allow_empty=True)
        objectives_list = self._model_objectives(objectives)
        if lifecycle_state is None:
            lifecycle_state = "draft"
        lifecycle_state = self._model_lifecycle(lifecycle_state)
        lifecycle_state, status = lifecycle_status_pair(lifecycle_state)
        with self.db.transaction() as conn:
            project = self._require_project_role(
                conn, project_reference, actor_id, "contributor")
            investigation_id = self.new_id()
            now = self.now_iso()
            conn.execute(
                "INSERT INTO investigations (id, project_id, initiator_id, "
                "execution_id, domain, config_json, status, validation_status, "
                "ai_assisted, shared_public, parent_ids_json, result_json, "
                "evidence_json, artifact_id, created_at, updated_at, title, "
                "question, description, objectives_json, lifecycle_state) "
                "VALUES (?, ?, ?, ?, ?, '{}', ?, 'unvalidated', 0, 0, "
                "'[]', '{}', '{}', NULL, ?, ?, ?, ?, ?, ?, ?)",
                (investigation_id, project["id"], actor_id, "", domain,
                 status, now, now, title, question, description,
                 json.dumps(objectives_list), lifecycle_state),
            )
            self._activity(
                conn, actor_id, "investigation.created",
                project_id=project["id"], org_id=project["org_id"],
                target_type="investigation", target_id=investigation_id,
                summary="created investigation: " + title,
                metadata={"investigation_id": investigation_id,
                          "lifecycle_state": lifecycle_state,
                          "status": status, "project_id": project["id"]})
            row = self._investigation_model_row(conn, investigation_id)
            return self._investigation_model_dict(conn, row)

    def get_investigation_record(self, actor_id: Optional[str],
                                 investigation_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._investigation_model_row(conn, investigation_id)
            if row is None:
                raise NotFoundError("investigation not found")
            role = self._investigation_effective_role(conn, row, actor_id)
            if role is None or ROLE_RANK.get(role, 0) < ROLE_RANK["viewer"]:
                # Hide investigation existence from unauthorized callers.
                raise NotFoundError("investigation not found")
            return self._investigation_model_dict(conn, row)

    def get_investigation_lifecycle_state(self, actor_id: Optional[str],
                                          investigation_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._investigation_model_row(conn, investigation_id)
            if row is None:
                raise NotFoundError("investigation not found")
            role = self._investigation_record_role(conn, row, actor_id)
            if ROLE_RANK.get(role, 0) < ROLE_RANK["viewer"]:
                raise ForbiddenError("insufficient investigation permission")
            return {
                "investigation_id": row["id"],
                "lifecycle_state": row["lifecycle_state"],
                "status": row["status"],
            }

    def update_investigation_record(
            self, actor_id: Optional[str], investigation_id: str,
            title: Optional[str] = None, question: Optional[str] = None,
            domain: Optional[str] = None,
            description: Optional[str] = None,
            objectives: Optional[List[Any]] = None,
            lifecycle_state: Optional[str] = None) -> Dict[str, Any]:
        if lifecycle_state is not None:
            raise ValidationError(
                "lifecycle_state cannot be changed with "
                "update_investigation_record; use transition_investigation_record")
        with self.db.transaction() as conn:
            row = self._investigation_model_row(conn, investigation_id)
            if row is None:
                raise NotFoundError("investigation not found")
            self._require_investigation_model_admin(conn, row, actor_id)
            if row["archived_at"] is not None:
                raise NotFoundError("investigation not found")
            updates: List[str] = []
            params: List[Any] = []
            if title is not None:
                updates.append("title = ?")
                params.append(clean_text(title, "title", max_length=200))
            if question is not None:
                updates.append("question = ?")
                params.append(clean_text(
                    question, "question", max_length=2000))
            if domain is not None:
                updates.append("domain = ?")
                params.append(clean_text(
                    domain, "domain", max_length=100, allow_empty=True))
            if description is not None:
                updates.append("description = ?")
                params.append(clean_text(
                    description, "description", max_length=4000,
                    allow_empty=True))
            if objectives is not None:
                updates.append("objectives_json = ?")
                params.append(json.dumps(self._model_objectives(objectives)))
            if not updates:
                return self._investigation_model_dict(conn, row)
            updates.append("updated_at = ?")
            params.append(self.now_iso())
            params.append(row["id"])
            conn.execute(
                "UPDATE investigations SET " + ", ".join(updates) +
                " WHERE id = ?", params)
            row = self._investigation_model_row(conn, investigation_id)
            return self._investigation_model_dict(conn, row)

    def list_investigation_records(
            self, actor_id: Optional[str], project_reference: str,
            lifecycle_state: Optional[str] = None,
            limit: int = 50, offset: int = 0) -> Dict[str, Any]:
        limit = max(1, min(int(limit), 100))
        offset = max(0, int(offset))
        with self.db.transaction() as conn:
            project = self._require_project_role(
                conn, project_reference, actor_id, "viewer")
            clauses = ["project_id = ?"]
            params: List[Any] = [project["id"]]
            if lifecycle_state is None:
                clauses.append("archived_at IS NULL")
                clauses.append("lifecycle_state <> 'archived'")
            else:
                clauses.append("lifecycle_state = ?")
                params.append(lifecycle_state)
            where = " AND ".join(clauses)
            total = conn.execute(
                "SELECT COUNT(*) AS n FROM investigations WHERE " + where,
                params).fetchone()["n"]
            rows = conn.execute(
                "SELECT * FROM investigations WHERE " + where +
                " ORDER BY created_at ASC, id ASC LIMIT ? OFFSET ?",
                params + [limit, offset]).fetchall()
            return {
                "project_id": project["id"],
                "items": [self._investigation_model_dict(conn, r)
                          for r in rows],
                "total": total,
                "limit": limit,
                "offset": offset,
            }

    def transition_investigation_record(
            self, investigation_id: str, project_id: str,
            actor_id: Optional[str], to_state: str,
            reason: Optional[str] = None) -> Dict[str, Any]:
        if not isinstance(to_state, str) or to_state not in LIFECYCLE_STATES:
            raise ValidationError(
                "to_state must be one of: " + ", ".join(LIFECYCLE_STATES))
        if reason is not None and not isinstance(reason, str):
            raise ValidationError("reason must be a string")
        reason_text = None
        if reason is not None:
            cleaned = clean_text(reason, "reason", max_length=2000,
                                 allow_empty=True)
            reason_text = cleaned or None
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            project = self._project_row(conn, project_id) if project_id else None
            if project is None:
                raise NotFoundError("investigation not found")
            row = self._investigation_model_row(conn, investigation_id)
            if row is None or row["project_id"] != project["id"]:
                raise NotFoundError("investigation not found")
            role = self._investigation_record_role(conn, row, actor["id"])
            current = row["lifecycle_state"]
            if current == "archived":
                target = self._archived_restore_target(conn, row["id"])
                if to_state != target:
                    raise ValidationError(
                        "an archived investigation can only be restored to "
                        "its state before archiving (%s)" % target)
                kind = "restore"
                minimum_role = "admin"
            else:
                allowed = LIFECYCLE_TRANSITIONS.get(current, ())
                if to_state not in allowed:
                    raise ValidationError(
                        "transition from %r to %r is not allowed"
                        % (current, to_state))
                kind = self._lifecycle_transition_kind(current, to_state)
                minimum_role = LIFECYCLE_TRANSITION_MIN_ROLE[(
                    current, to_state)]
            if ROLE_RANK.get(role, 0) < ROLE_RANK[minimum_role]:
                raise ForbiddenError("insufficient investigation permission")
            if kind in REASON_REQUIRED_KINDS:
                non_space = len("".join((reason_text or "").split()))
                if non_space < 3:
                    raise ValidationError(
                        "a reason of at least 3 non-space characters is "
                        "required to %s an investigation" % kind)
            lifecycle_state, status = lifecycle_status_pair(to_state)
            now = self.now_iso()
            if to_state == "archived":
                archived_at = now
            elif current == "archived":
                archived_at = None
            else:
                archived_at = row["archived_at"]
            conn.execute(
                "UPDATE investigations SET lifecycle_state = ?, status = ?, "
                "archived_at = ?, updated_at = ? WHERE id = ?",
                (lifecycle_state, status, archived_at, now, row["id"]))
            event_id = self.new_id()
            conn.execute(
                "INSERT INTO investigation_lifecycle_events(id, "
                "investigation_id, from_state, to_state, actor_id, reason, "
                "metadata_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (event_id, row["id"], current, lifecycle_state, actor["id"],
                 reason_text, json.dumps({"kind": kind}, sort_keys=True), now))
            self._activity(
                conn, actor["id"], "investigation.transitioned",
                project_id=project["id"], org_id=project["org_id"],
                target_type="investigation", target_id=row["id"],
                summary="transitioned investigation from %s to %s"
                        % (current, lifecycle_state),
                metadata={"from_state": current,
                          "to_state": lifecycle_state,
                          "kind": kind,
                          "reason": reason_text,
                          "event_id": event_id})
            updated = self._investigation_model_row(conn, row["id"])
            return self._investigation_model_dict(conn, updated)

    def list_investigation_lifecycle_events(
            self, actor_id: Optional[str], investigation_id: str,
            project_id: Optional[str] = None) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._investigation_model_row(conn, investigation_id)
            if row is None:
                raise NotFoundError("investigation not found")
            if project_id is not None:
                project = self._project_row(conn, project_id)
                if project is None or project["id"] != row["project_id"]:
                    raise NotFoundError("investigation not found")
            role = self._investigation_record_role(conn, row, actor_id)
            if ROLE_RANK.get(role, 0) < ROLE_RANK["viewer"]:
                raise ForbiddenError("insufficient investigation permission")
            rows = conn.execute(
                "SELECT * FROM investigation_lifecycle_events "
                "WHERE investigation_id = ? "
                "ORDER BY created_at ASC, rowid ASC",
                (row["id"],)).fetchall()
            items = [{
                "id": r["id"],
                "investigation_id": r["investigation_id"],
                "from_state": r["from_state"],
                "to_state": r["to_state"],
                "actor_id": r["actor_id"],
                "reason": r["reason"],
                "metadata": self._json_load(r["metadata_json"], {}),
                "created_at": r["created_at"],
            } for r in rows]
            return {"investigation_id": row["id"], "items": items,
                    "total": len(items)}

    def archive_investigation_record(
            self, actor_id: Optional[str], investigation_id: str,
            reason: Optional[str] = None) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._investigation_model_row(conn, investigation_id)
            if row is None:
                raise NotFoundError("investigation not found")
            if (row["archived_at"] is not None
                    and row["lifecycle_state"] == "archived"):
                role = self._investigation_record_role(conn, row, actor_id)
                if ROLE_RANK.get(role, 0) < ROLE_RANK["admin"]:
                    raise ForbiddenError("insufficient investigation permission")
                return self._investigation_model_dict(conn, row)
            project_id = row["project_id"]
        return self.transition_investigation_record(
            investigation_id, project_id, actor_id, "archived", reason=reason)
