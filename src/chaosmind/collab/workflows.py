"""Persistence for Phase 11 problem workflow runs."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from .errors import ForbiddenError, NotFoundError, ValidationError
from .knowledge import VALIDATION_STATUSES


def _problem_workflow_to_dict(row) -> Dict[str, Any]:
    data: Dict[str, Any] = {
        "id": row["id"],
        "project_id": row["project_id"],
        "actor_id": row["actor_id"],
        "visibility": row["visibility"],
        "domain": row["domain"],
        "problem_name": row["problem_name"],
        "status": row["status"],
        "validation_status": row["validation_status"],
        "config": json.loads(row["config_json"]),
        "decomposition": json.loads(row["decomposition_json"]),
        "stages": json.loads(row["stages_json"]),
        "validation": json.loads(row["validation_json"]),
        "reusable_result": json.loads(row["reusable_json"]),
        "result": json.loads(row["result_json"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }
    return data


def _workflow_share_to_dict(share) -> Dict[str, Any]:
    return {
        "id": share["id"],
        "workflow_id": share["workflow_id"],
        "user_id": share["user_id"],
        "permission": share["permission"],
        "shared_by": share["shared_by"],
        "created_at": share["created_at"],
    }


class WorkflowMixin:
    def save_problem_workflow(
            self, actor_id: Optional[str], project_reference: str,
            workflow_result: Dict[str, Any], domain: Optional[str] = None,
            config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if not isinstance(workflow_result, dict):
            raise ValidationError("workflow_result must be a dict")
        validation = workflow_result.get("validation")
        if not isinstance(validation, dict) or "status" not in validation:
            raise ValidationError("workflow_result needs a validation status")
        with self.db.transaction() as conn:
            project = self._require_project_role(
                conn, project_reference, actor_id, "contributor")
            decomposition_json = json.dumps(
                workflow_result.get("decomposition") or {}, default=str)
            stages_json = json.dumps(
                workflow_result.get("stages") or [], default=str)
            validation_json = json.dumps(
                validation, default=str)
            reusable_json = json.dumps(
                workflow_result.get("reusable_result") or {}, default=str)
            result_json = json.dumps(workflow_result, default=str)
            config_json = json.dumps(config, default=str) if config is not None else "{}"
            problem_name = workflow_result.get("problem_name") or ""
            workflow_id = workflow_result.get("workflow_id") or self.new_id()
            now = self.now_iso()
            conn.execute(
                "INSERT INTO problem_workflows(id, project_id, actor_id, "
                "domain, problem_name, status, validation_status, "
                "config_json, decomposition_json, stages_json, validation_json, "
                "reusable_json, result_json, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (workflow_id, project["id"], actor_id, domain, problem_name,
                 "completed", validation["status"], config_json,
                 decomposition_json, stages_json, validation_json,
                 reusable_json, result_json, now, now))
            self._activity(
                conn, actor_id, "problem_workflow.saved",
                project_id=project["id"],
                org_id=project["org_id"],
                target_type="problem_workflow", target_id=workflow_id,
                summary="saved problem workflow: " + problem_name,
                metadata={"workflow_id": workflow_id,
                          "problem_name": problem_name})
            row = conn.execute(
                "SELECT * FROM problem_workflows WHERE id = ?",
                (workflow_id,)).fetchone()
            return _problem_workflow_to_dict(row)

    def _problem_workflow_row(self, conn: Any, workflow_id: str):
        return conn.execute(
            "SELECT * FROM problem_workflows WHERE id = ?",
            (workflow_id,)).fetchone()

    def _problem_workflow_share_for(self, conn: Any, workflow_id: str,
                                     user_id: str):
        return conn.execute(
            "SELECT * FROM workflow_shares WHERE workflow_id = ? AND user_id = ?",
            (workflow_id, user_id)).fetchone()

    def _problem_workflow_share_rows(self, conn: Any,
                                      workflow_id: str) -> list:
        return conn.execute(
            "SELECT * FROM workflow_shares WHERE workflow_id = ? "
            "ORDER BY created_at ASC, id ASC",
            (workflow_id,)).fetchall()

    def _require_problem_workflow_read(self, conn: Any, row: Any,
                                        actor_id: Optional[str]) -> None:
        if actor_id is not None and (
                actor_id == row["actor_id"] or
                self._problem_workflow_share_for(
                    conn, row["id"], actor_id) is not None):
            return
        if row["visibility"] == "project":
            try:
                self._require_project_role(
                    conn, row["project_id"], actor_id, "viewer")
            except Exception:
                raise NotFoundError("problem workflow not found")
        else:
            raise NotFoundError("problem workflow not found")

    def _require_problem_workflow_sharer(self, conn: Any, row: Any,
                                          actor_id: Optional[str]) -> None:
        if actor_id != row["actor_id"]:
            self._require_project_role(
                conn, row["project_id"], actor_id, "admin")

    def get_problem_workflow(
            self, actor_id: Optional[str], workflow_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._problem_workflow_row(conn, workflow_id)
            if row is None:
                raise NotFoundError("problem workflow not found")
            self._require_problem_workflow_read(conn, row, actor_id)
            return _problem_workflow_to_dict(row)

    def share_problem_workflow(
            self, actor_id: Optional[str], workflow_id: str,
            target_user_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._problem_workflow_row(conn, workflow_id)
            if row is None:
                raise NotFoundError("problem workflow not found")
            self._require_problem_workflow_sharer(conn, row, actor_id)
            target = conn.execute(
                "SELECT * FROM users WHERE id = ?",
                (target_user_id,)).fetchone()
            if target is None:
                raise NotFoundError("user not found")
            if target_user_id == row["actor_id"]:
                raise ForbiddenError(
                    "a problem workflow cannot be shared with its creator")
            now = self.now_iso()
            conn.execute(
                "INSERT INTO workflow_shares(id, workflow_id, user_id, "
                "permission, shared_by, created_at) VALUES (?, ?, ?, "
                "'view', ?, ?) "
                "ON CONFLICT(workflow_id, user_id) DO UPDATE SET "
                "permission=excluded.permission, "
                "shared_by=excluded.shared_by",
                (self.new_id(), workflow_id, target_user_id, actor_id, now))
            conn.execute(
                "UPDATE problem_workflows SET shared_at = ? WHERE id = ?",
                (now, workflow_id))
            share = self._problem_workflow_share_for(
                conn, workflow_id, target_user_id)
            return _workflow_share_to_dict(share)

    def revoke_problem_workflow_share(
            self, actor_id: Optional[str], workflow_id: str,
            target_user_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._problem_workflow_row(conn, workflow_id)
            if row is None:
                raise NotFoundError("problem workflow not found")
            self._require_problem_workflow_sharer(conn, row, actor_id)
            share = self._problem_workflow_share_for(
                conn, workflow_id, target_user_id)
            if share is None:
                raise NotFoundError("workflow share not found")
            conn.execute(
                "DELETE FROM workflow_shares "
                "WHERE workflow_id = ? AND user_id = ?",
                (workflow_id, target_user_id))
            conn.execute(
                "UPDATE problem_workflows SET shared_at = NULL WHERE id = ?",
                (workflow_id,))
            return {"workflow_id": workflow_id,
                    "user_id": target_user_id, "revoked": True}

    def list_problem_workflow_shares(
            self, actor_id: Optional[str], workflow_id: str
    ) -> List[Dict[str, Any]]:
        with self.db.transaction() as conn:
            row = self._problem_workflow_row(conn, workflow_id)
            if row is None:
                raise NotFoundError("problem workflow not found")
            self._require_problem_workflow_read(conn, row, actor_id)
            shares = self._problem_workflow_share_rows(conn, workflow_id)
            return [_workflow_share_to_dict(share) for share in shares]

    def set_problem_workflow_visibility(
            self, actor_id: Optional[str], workflow_id: str,
            visibility: str) -> Dict[str, Any]:
        if visibility not in ("project", "private"):
            raise ValidationError(
                "visibility must be 'project' or 'private'")
        with self.db.transaction() as conn:
            row = self._problem_workflow_row(conn, workflow_id)
            if row is None:
                raise NotFoundError("problem workflow not found")
            self._require_problem_workflow_sharer(conn, row, actor_id)
            conn.execute(
                "UPDATE problem_workflows SET visibility = ? WHERE id = ?",
                (visibility, workflow_id))
            row = self._problem_workflow_row(conn, workflow_id)
            return _problem_workflow_to_dict(row)

    def publish_problem_workflow(
            self, actor_id: Optional[str], workflow_id: str,
            visibility: Optional[str] = None) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._problem_workflow_row(conn, workflow_id)
            if row is None:
                raise NotFoundError("problem workflow not found")
            self._require_problem_workflow_sharer(conn, row, actor_id)
            if row["status"] != "completed":
                raise ValidationError(
                    "problem workflow must be completed")
            result_text = (row["result_json"] or "").strip()
            if not result_text or result_text in ("{}", "null"):
                raise ValidationError(
                    "problem workflow has no result")
            try:
                result = json.loads(result_text)
            except Exception:
                raise ValidationError(
                    "problem workflow result is not valid JSON")
            if not isinstance(result, dict) or not result:
                raise ValidationError(
                    "problem workflow has no result")
            try:
                validation = json.loads(row["validation_json"] or "{}")
            except Exception:
                validation = {}
            if not isinstance(validation, dict):
                validation = {}
            domain = row["domain"] or ""
            problem_name = row["problem_name"] or ""
            workflow_validation_status = row["validation_status"] or ""
            if workflow_validation_status in VALIDATION_STATUSES:
                validation_status = workflow_validation_status
            else:
                validation_status = "human_authored"
            if visibility is None:
                # knowledge_assets.visibility only allows "public" or
                # "project"; a private workflow maps to the project-scoped
                # knowledge visibility.
                visibility = "project"
            description = (
                "Problem workflow result for domain " + (domain or "unknown") +
                " with validation status " + validation_status + ".")
            summary = {
                "domain": domain,
                "problem_name": problem_name,
                "validation_status": validation_status,
                "result": result,
                "validation": validation,
            }
            content_text = json.dumps(summary, sort_keys=True, default=str)
            metadata = {
                "problem_workflow_id": workflow_id,
                "domain": domain,
                "validation_status": validation_status,
            }
            title = problem_name or domain or "problem workflow result"
            asset = self.publish_knowledge(
                actor_id, row["project_id"], "problem_spec", title,
                description=description, content_text=content_text,
                source_artifact_id=None,
                source_investigation_id=None,
                validation_status=validation_status,
                ai_generated=False, metadata=metadata,
                visibility=visibility)
            asset["workflow_id"] = workflow_id
            return asset
