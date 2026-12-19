"""Persistence for Phase 11 problem workflow runs."""

from __future__ import annotations

import json
from typing import Any, Dict, Optional

from .errors import NotFoundError, ValidationError


def _problem_workflow_to_dict(row) -> Dict[str, Any]:
    data: Dict[str, Any] = {
        "id": row["id"],
        "project_id": row["project_id"],
        "actor_id": row["actor_id"],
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

    def get_problem_workflow(
            self, actor_id: Optional[str], workflow_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM problem_workflows WHERE id = ?",
                (workflow_id,)).fetchone()
            if row is None:
                raise NotFoundError("problem workflow not found")
            data = _problem_workflow_to_dict(row)
            try:
                self._require_project_role(
                    conn, data["project_id"], actor_id, "viewer")
            except Exception:
                raise NotFoundError("problem workflow not found")
            return data
