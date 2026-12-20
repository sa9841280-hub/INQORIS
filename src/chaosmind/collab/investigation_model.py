"""Service methods for the Phase 13 investigation model."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from .base import ROLE_RANK
from .errors import NotFoundError, ValidationError
from .security import clean_text

LIFECYCLE_STATES = ("draft", "active", "concluded")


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
    def _model_lifecycle(value: Any, *, allow_archived: bool = False) -> str:
        if not isinstance(value, str):
            raise ValidationError("lifecycle_state must be a string")
        if value == "archived" and not allow_archived:
            raise ValidationError(
                "lifecycle_state 'archived' is set only by the archive method")
        if value not in LIFECYCLE_STATES:
            raise ValidationError(
                "lifecycle_state must be one of: " +
                ", ".join(LIFECYCLE_STATES))
        return value

    def _require_investigation_model_admin(self, conn: Any, row: Any,
                                           actor_id: Optional[str]) -> None:
        self._require_actor(conn, actor_id)
        if actor_id == row["initiator_id"]:
            return
        self._require_project_role(conn, row["project_id"], actor_id, "admin")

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
                "VALUES (?, ?, ?, ?, ?, '{}', 'pending', 'unvalidated', 0, 0, "
                "'[]', '{}', '{}', NULL, ?, ?, ?, ?, ?, ?, ?)",
                (investigation_id, project["id"], actor_id, "", domain, now,
                 now, title, question, description,
                 json.dumps(objectives_list), lifecycle_state),
            )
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

    def update_investigation_record(
            self, actor_id: Optional[str], investigation_id: str,
            title: Optional[str] = None, question: Optional[str] = None,
            domain: Optional[str] = None,
            description: Optional[str] = None,
            objectives: Optional[List[Any]] = None,
            lifecycle_state: Optional[str] = None) -> Dict[str, Any]:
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
            if lifecycle_state is not None:
                updates.append("lifecycle_state = ?")
                params.append(self._model_lifecycle(lifecycle_state))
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

    def archive_investigation_record(self, actor_id: Optional[str],
                                     investigation_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._investigation_model_row(conn, investigation_id)
            if row is None:
                raise NotFoundError("investigation not found")
            self._require_investigation_model_admin(conn, row, actor_id)
            if (row["archived_at"] is not None
                    and row["lifecycle_state"] == "archived"):
                return self._investigation_model_dict(conn, row)
            now = self.now_iso()
            conn.execute(
                "UPDATE investigations SET archived_at = ?, "
                "lifecycle_state = 'archived', updated_at = ? WHERE id = ?",
                (now, now, row["id"]))
            row = self._investigation_model_row(conn, investigation_id)
            return self._investigation_model_dict(conn, row)
