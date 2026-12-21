"""Experiment data model and orchestration for Phase 14."""

from __future__ import annotations

import json
import math
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from chaosmind.reproducibility.seeding import config_fingerprint, derive_seed

from .errors import (
    ConflictError,
    NotFoundError,
    ValidationError,
    VersionConflictError,
)
from .execution_adapters import (
    DEFAULT_TIMEOUT_SECONDS,
    MAX_INPUT_BYTES,
    MAX_TIMEOUT_SECONDS,
    ExecutionOutcome,
    ExecutionRequest,
    get_adapter,
)
from .security import clean_text

EXPERIMENT_STATES = (
    "draft", "planned", "queued", "running", "completed", "failed",
    "cancelled",
)
EXPERIMENT_EXECUTION_MODES = ("simulated", "automated", "external")

# Allowed state transitions. Nothing else is allowed.
EXPERIMENT_TRANSITIONS = {
    "draft": ("planned", "cancelled"),
    "planned": ("queued", "cancelled"),
    "queued": ("running", "cancelled"),
    "running": ("completed", "failed", "cancelled"),
    "failed": ("queued",),
    "completed": (),
    "cancelled": (),
}

EXPERIMENT_UPDATABLE_FIELDS = (
    "title", "objective", "hypothesis_id", "group_id", "strategy",
    "inputs", "parameters", "constraints", "success_criteria", "metrics",
)


class ExperimentMixin:
    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    def _experiment_row(self, conn: Any, experiment_id: str) -> Any:
        return conn.execute(
            "SELECT * FROM experiments WHERE id = ?", (experiment_id,)
        ).fetchone()

    def _experiment_dict(self, row: Any) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "project_id": row["project_id"],
            "investigation_id": row["investigation_id"],
            "group_id": row["group_id"],
            "title": row["title"],
            "objective": row["objective"],
            "hypothesis_id": row["hypothesis_id"],
            "strategy": row["strategy"],
            "state": row["state"],
            "execution_mode": row["execution_mode"],
            "inputs": self._json_load(row["inputs_json"], {}),
            "parameters": self._json_load(row["parameters_json"], {}),
            "constraints": self._json_load(row["constraints_json"], {}),
            "success_criteria": self._json_load(
                row["success_criteria_json"], []),
            "metrics": self._json_load(row["metrics_json"], []),
            "config_fingerprint": row["config_fingerprint"],
            "created_by": row["created_by"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "archived_at": row["archived_at"],
            "version": int(row["version"]),
        }

    @staticmethod
    def _experiment_json(value: Any, field: str, kind: type) -> Any:
        if value is None:
            return {} if kind is dict else []
        if not isinstance(value, kind):
            raise ValidationError(
                field + " must be a JSON " +
                ("object" if kind is dict else "array"))
        try:
            encoded = json.dumps(
                value, sort_keys=True, ensure_ascii=False,
                separators=(",", ":"), allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValidationError(
                field + " must be finite JSON data") from exc
        return json.loads(encoded)

    @staticmethod
    def _experiment_json_text(value: Any) -> str:
        return json.dumps(
            value, sort_keys=True, ensure_ascii=False,
            separators=(",", ":"), allow_nan=False)

    @staticmethod
    def _experiment_fingerprint(inputs: Dict[str, Any],
                                parameters: Dict[str, Any]) -> str:
        return config_fingerprint({"inputs": inputs,
                                   "parameters": parameters})

    @staticmethod
    def _experiment_optional_text(value: Any, field: str,
                                  max_length: int = 200) -> Optional[str]:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValidationError(field + " must be a string or null")
        cleaned = clean_text(value, field, max_length=max_length,
                             allow_empty=True)
        return cleaned or None

    @staticmethod
    def _experiment_required_reason(reason: Any, action: str) -> str:
        if reason is not None and not isinstance(reason, str):
            raise ValidationError("reason must be a string")
        cleaned = clean_text(reason, "reason", max_length=2000,
                             allow_empty=True) if reason is not None else ""
        if len("".join(cleaned.split())) < 3:
            raise ValidationError(
                "a reason of at least 3 non-space characters is required to "
                + action)
        return cleaned

    @staticmethod
    def _experiment_transition_reason(reason: Any) -> Optional[str]:
        if reason is not None and not isinstance(reason, str):
            raise ValidationError("reason must be a string")
        if reason is None:
            return None
        cleaned = clean_text(reason, "reason", max_length=2000,
                             allow_empty=True)
        return cleaned or None

    # ------------------------------------------------------------------
    # Public methods
    # ------------------------------------------------------------------
    def create_experiment(
            self, actor_id: Optional[str], project_id: str,
            investigation_id: str, title: str,
            objective: Optional[str] = None,
            hypothesis_id: Optional[str] = None,
            group_id: Optional[str] = None,
            strategy: str = "manual",
            execution_mode: str = "simulated",
            inputs: Optional[Dict[str, Any]] = None,
            parameters: Optional[Dict[str, Any]] = None,
            constraints: Optional[Dict[str, Any]] = None,
            success_criteria: Optional[List[Any]] = None,
            metrics: Optional[List[Any]] = None) -> Dict[str, Any]:
        if not isinstance(investigation_id, str) or not investigation_id:
            raise ValidationError("investigation_id is required")
        title = clean_text(title, "title", max_length=200)
        if objective is not None:
            objective = clean_text(
                objective, "objective", max_length=4000,
                allow_empty=True) or None
        hypothesis_id = self._experiment_optional_text(
            hypothesis_id, "hypothesis_id")
        group_id = self._experiment_optional_text(group_id, "group_id")
        if not isinstance(strategy, str) or not strategy.strip():
            raise ValidationError("strategy must be a non-empty string")
        strategy = clean_text(strategy, "strategy", max_length=100)
        if (not isinstance(execution_mode, str)
                or execution_mode not in EXPERIMENT_EXECUTION_MODES):
            raise ValidationError(
                "execution_mode must be one of: "
                + ", ".join(EXPERIMENT_EXECUTION_MODES))
        inputs_obj = self._experiment_json(inputs, "inputs", dict)
        parameters_obj = self._experiment_json(
            parameters, "parameters", dict)
        constraints_obj = self._experiment_json(
            constraints, "constraints", dict)
        criteria_obj = self._experiment_json(
            success_criteria, "success_criteria", list)
        metrics_obj = self._experiment_json(metrics, "metrics", list)
        fingerprint = self._experiment_fingerprint(
            inputs_obj, parameters_obj)
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            project = self._require_project_role(
                conn, project_id, actor["id"], "contributor")
            investigation = conn.execute(
                "SELECT * FROM investigations WHERE id = ?",
                (investigation_id,)).fetchone()
            if (investigation is None
                    or investigation["project_id"] != project["id"]):
                raise NotFoundError(
                    "investigation not found in this project")
            experiment_id = self.new_id()
            now = self.now_iso()
            conn.execute(
                "INSERT INTO experiments (id, project_id, investigation_id, "
                "group_id, title, objective, hypothesis_id, strategy, state, "
                "execution_mode, inputs_json, parameters_json, "
                "constraints_json, success_criteria_json, metrics_json, "
                "config_fingerprint, created_by, created_at, updated_at, "
                "archived_at, version) VALUES (?, ?, ?, ?, ?, ?, ?, ?, "
                "'draft', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, 1)",
                (experiment_id, project["id"], investigation_id, group_id,
                 title, objective, hypothesis_id, strategy, execution_mode,
                 self._experiment_json_text(inputs_obj),
                 self._experiment_json_text(parameters_obj),
                 self._experiment_json_text(constraints_obj),
                 self._experiment_json_text(criteria_obj),
                 self._experiment_json_text(metrics_obj),
                 fingerprint, actor["id"], now, now),
            )
            conn.execute(
                "INSERT INTO investigation_refs(id, investigation_id, "
                "target_type, target_id, label, note, linked_by, "
                "created_at) VALUES (?, ?, 'experiment', ?, ?, NULL, ?, ?)",
                (self.new_id(), investigation_id, experiment_id, title,
                 actor["id"], now))
            self._activity(
                conn, actor["id"], "experiment.created",
                project_id=project["id"], org_id=project["org_id"],
                target_type="experiment", target_id=experiment_id,
                summary="created experiment: " + title,
                metadata={"experiment_id": experiment_id,
                          "investigation_id": investigation_id,
                          "state": "draft",
                          "execution_mode": execution_mode})
            row = self._experiment_row(conn, experiment_id)
            return self._experiment_dict(row)

    def get_experiment(self, actor_id: Optional[str],
                       experiment_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._experiment_row(conn, experiment_id)
            if row is None:
                raise NotFoundError("experiment not found")
            self._require_project_role(
                conn, row["project_id"], actor_id, "viewer")
            return self._experiment_dict(row)

    def list_experiments(
            self, actor_id: Optional[str], project_id: str,
            investigation_id: Optional[str] = None,
            group_id: Optional[str] = None,
            state: Optional[str] = None,
            include_archived: bool = False) -> Dict[str, Any]:
        if state is not None and state not in EXPERIMENT_STATES:
            raise ValidationError(
                "state must be one of: " + ", ".join(EXPERIMENT_STATES))
        with self.db.transaction() as conn:
            project = self._require_project_role(
                conn, project_id, actor_id, "viewer")
            clauses = ["project_id = ?"]
            params: List[Any] = [project["id"]]
            if not include_archived:
                clauses.append("archived_at IS NULL")
            if investigation_id is not None:
                clauses.append("investigation_id = ?")
                params.append(investigation_id)
            if group_id is not None:
                clauses.append("group_id = ?")
                params.append(group_id)
            if state is not None:
                clauses.append("state = ?")
                params.append(state)
            rows = conn.execute(
                "SELECT * FROM experiments WHERE " + " AND ".join(clauses) +
                " ORDER BY created_at ASC, id ASC", params).fetchall()
            items = [self._experiment_dict(r) for r in rows]
            return {"project_id": project["id"], "items": items,
                    "total": len(items)}

    def update_experiment(self, actor_id: Optional[str],
                          experiment_id: str,
                          **fields: Any) -> Dict[str, Any]:
        base_version = fields.pop("base_version", None)
        if any(key in fields for key in ("state", "execution_mode")):
            raise ValidationError(
                "state and execution_mode cannot be changed with "
                "update_experiment; use transition_experiment or "
                "set_execution_mode")
        unknown = sorted(set(fields) - set(EXPERIMENT_UPDATABLE_FIELDS))
        if unknown:
            raise ValidationError(
                "unknown experiment field: " + ", ".join(unknown))
        if base_version is not None and (
                isinstance(base_version, bool)
                or not isinstance(base_version, int)):
            raise ValidationError("base_version must be an integer")
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            row = self._experiment_row(conn, experiment_id)
            if row is None:
                raise NotFoundError("experiment not found")
            self._require_project_role(
                conn, row["project_id"], actor["id"], "contributor")
            if row["archived_at"] is not None:
                raise ValidationError("archived experiment cannot be updated")
            current_version = int(row["version"])
            if base_version is not None and base_version != current_version:
                raise VersionConflictError(
                    "experiment was modified by another update",
                    details={"current_version": current_version,
                             "base_version": base_version})
            updates: List[str] = []
            params: List[Any] = []
            if "title" in fields:
                updates.append("title = ?")
                params.append(clean_text(
                    fields["title"], "title", max_length=200))
            if "objective" in fields:
                updates.append("objective = ?")
                params.append(self._experiment_optional_text(
                    fields["objective"], "objective", max_length=4000))
            if "hypothesis_id" in fields:
                updates.append("hypothesis_id = ?")
                params.append(self._experiment_optional_text(
                    fields["hypothesis_id"], "hypothesis_id"))
            if "group_id" in fields:
                updates.append("group_id = ?")
                params.append(self._experiment_optional_text(
                    fields["group_id"], "group_id"))
            if "strategy" in fields:
                value = fields["strategy"]
                if not isinstance(value, str) or not value.strip():
                    raise ValidationError(
                        "strategy must be a non-empty string")
                updates.append("strategy = ?")
                params.append(clean_text(value, "strategy", max_length=100))
            if "inputs" in fields:
                obj = self._experiment_json(fields["inputs"], "inputs", dict)
                updates.append("inputs_json = ?")
                params.append(self._experiment_json_text(obj))
            if "parameters" in fields:
                obj = self._experiment_json(
                    fields["parameters"], "parameters", dict)
                updates.append("parameters_json = ?")
                params.append(self._experiment_json_text(obj))
            if "constraints" in fields:
                obj = self._experiment_json(
                    fields["constraints"], "constraints", dict)
                updates.append("constraints_json = ?")
                params.append(self._experiment_json_text(obj))
            if "success_criteria" in fields:
                obj = self._experiment_json(
                    fields["success_criteria"], "success_criteria", list)
                updates.append("success_criteria_json = ?")
                params.append(self._experiment_json_text(obj))
            if "metrics" in fields:
                obj = self._experiment_json(fields["metrics"], "metrics", list)
                updates.append("metrics_json = ?")
                params.append(self._experiment_json_text(obj))
            if not updates:
                return self._experiment_dict(row)
            if "inputs" in fields or "parameters" in fields:
                inputs_obj = (
                    self._experiment_json(fields["inputs"], "inputs", dict)
                    if "inputs" in fields
                    else self._json_load(row["inputs_json"], {}))
                parameters_obj = (
                    self._experiment_json(
                        fields["parameters"], "parameters", dict)
                    if "parameters" in fields
                    else self._json_load(row["parameters_json"], {}))
                updates.append("config_fingerprint = ?")
                params.append(
                    self._experiment_fingerprint(inputs_obj, parameters_obj))
            updates.append("version = ?")
            params.append(current_version + 1)
            updates.append("updated_at = ?")
            params.append(self.now_iso())
            params.append(row["id"])
            params.append(current_version)
            cur = conn.execute(
                "UPDATE experiments SET " + ", ".join(updates) +
                " WHERE id = ? AND version = ?", params)
            if cur.rowcount == 0:
                raise VersionConflictError(
                    "experiment was modified by another update",
                    details={"current_version": current_version,
                             "base_version": base_version})
            return self._experiment_dict(
                self._experiment_row(conn, row["id"]))

    def set_execution_mode(self, actor_id: Optional[str],
                           experiment_id: str, execution_mode: str,
                           base_version: Optional[int] = None) -> Dict[str, Any]:
        if (not isinstance(execution_mode, str)
                or execution_mode not in EXPERIMENT_EXECUTION_MODES):
            raise ValidationError(
                "execution_mode must be one of: "
                + ", ".join(EXPERIMENT_EXECUTION_MODES))
        if base_version is not None and (
                isinstance(base_version, bool)
                or not isinstance(base_version, int)):
            raise ValidationError("base_version must be an integer")
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            row = self._experiment_row(conn, experiment_id)
            if row is None:
                raise NotFoundError("experiment not found")
            self._require_project_role(
                conn, row["project_id"], actor["id"], "contributor")
            if row["archived_at"] is not None:
                raise ValidationError(
                    "archived experiment cannot change execution_mode")
            existing_run = conn.execute(
                "SELECT 1 FROM experiment_runs WHERE experiment_id = ? "
                "LIMIT 1", (experiment_id,)).fetchone()
            if existing_run is not None:
                raise ValidationError(
                    "execution_mode cannot change after a run exists")
            current_version = int(row["version"])
            if base_version is not None and base_version != current_version:
                raise VersionConflictError(
                    "experiment was modified by another update",
                    details={"current_version": current_version,
                             "base_version": base_version})
            if row["execution_mode"] == execution_mode:
                return self._experiment_dict(row)
            now = self.now_iso()
            cur = conn.execute(
                "UPDATE experiments SET execution_mode = ?, updated_at = ?, "
                "version = version + 1 WHERE id = ? AND version = ?",
                (execution_mode, now, row["id"], current_version))
            if cur.rowcount == 0:
                raise VersionConflictError(
                    "experiment was modified by another update",
                    details={"current_version": current_version,
                             "base_version": base_version})
            return self._experiment_dict(
                self._experiment_row(conn, row["id"]))

    # ------------------------------------------------------------------
    # Dependencies
    # ------------------------------------------------------------------
    def add_experiment_dependency(self, actor_id: Optional[str],
                                  experiment_id: str,
                                  depends_on_id: str) -> Dict[str, Any]:
        if (not isinstance(experiment_id, str) or not experiment_id
                or not isinstance(depends_on_id, str) or not depends_on_id):
            raise ValidationError(
                "experiment_id and depends_on_id are required")
        if experiment_id == depends_on_id:
            raise ValidationError("an experiment cannot depend on itself")
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            exp = self._experiment_row(conn, experiment_id)
            if exp is None:
                raise NotFoundError("experiment not found")
            project = self._require_project_role(
                conn, exp["project_id"], actor["id"], "contributor")
            if exp["archived_at"] is not None:
                raise ValidationError(
                    "archived experiment cannot change dependencies")
            dep = self._experiment_row(conn, depends_on_id)
            if dep is None:
                raise NotFoundError("dependency experiment not found")
            if dep["project_id"] != exp["project_id"]:
                raise ValidationError(
                    "dependency experiment must be in the same project")
            if dep["archived_at"] is not None:
                raise ValidationError(
                    "an archived experiment cannot be a dependency")
            existing = conn.execute(
                "SELECT 1 FROM experiment_dependencies "
                "WHERE experiment_id = ? AND depends_on_id = ?",
                (experiment_id, depends_on_id)).fetchone()
            if existing is not None:
                raise ConflictError("experiment dependency already exists")
            cycle = conn.execute(
                "WITH RECURSIVE deps(id) AS ("
                "SELECT depends_on_id FROM experiment_dependencies "
                "WHERE experiment_id = ? "
                "UNION SELECT d.depends_on_id FROM experiment_dependencies d "
                "JOIN deps ON d.experiment_id = deps.id"
                ") SELECT 1 FROM deps WHERE id = ? LIMIT 1",
                (depends_on_id, experiment_id)).fetchone()
            if cycle is not None:
                raise ValidationError(
                    "experiment dependency would create a cycle")
            now = self.now_iso()
            conn.execute(
                "INSERT INTO experiment_dependencies(experiment_id, "
                "depends_on_id, created_at) VALUES (?, ?, ?)",
                (experiment_id, depends_on_id, now))
            self._activity(
                conn, actor["id"], "experiment.dependency_added",
                project_id=project["id"], org_id=project["org_id"],
                target_type="experiment", target_id=experiment_id,
                summary="added experiment dependency",
                metadata={"experiment_id": experiment_id,
                          "depends_on_id": depends_on_id})
            return {"experiment_id": experiment_id,
                    "depends_on_id": depends_on_id,
                    "created_at": now}

    def remove_experiment_dependency(self, actor_id: Optional[str],
                                     experiment_id: str,
                                     depends_on_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            exp = self._experiment_row(conn, experiment_id)
            if exp is None:
                raise NotFoundError("experiment not found")
            project = self._require_project_role(
                conn, exp["project_id"], actor["id"], "contributor")
            if exp["archived_at"] is not None:
                raise ValidationError(
                    "archived experiment cannot change dependencies")
            existing = conn.execute(
                "SELECT 1 FROM experiment_dependencies "
                "WHERE experiment_id = ? AND depends_on_id = ?",
                (experiment_id, depends_on_id)).fetchone()
            if existing is None:
                raise NotFoundError("experiment dependency not found")
            conn.execute(
                "DELETE FROM experiment_dependencies "
                "WHERE experiment_id = ? AND depends_on_id = ?",
                (experiment_id, depends_on_id))
            self._activity(
                conn, actor["id"], "experiment.dependency_removed",
                project_id=project["id"], org_id=project["org_id"],
                target_type="experiment", target_id=experiment_id,
                summary="removed experiment dependency",
                metadata={"experiment_id": experiment_id,
                          "depends_on_id": depends_on_id})
            return {"experiment_id": experiment_id,
                    "depends_on_id": depends_on_id, "removed": True}

    def list_experiment_dependencies(self, actor_id: Optional[str],
                                     experiment_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            exp = self._experiment_row(conn, experiment_id)
            if exp is None:
                raise NotFoundError("experiment not found")
            self._require_project_role(
                conn, exp["project_id"], actor_id, "viewer")
            rows = conn.execute(
                "SELECT * FROM experiment_dependencies "
                "WHERE experiment_id = ? ORDER BY depends_on_id ASC",
                (experiment_id,)).fetchall()
            items = [{"experiment_id": r["experiment_id"],
                      "depends_on_id": r["depends_on_id"],
                      "created_at": r["created_at"]} for r in rows]
            return {"experiment_id": experiment_id,
                    "dependencies": [r["depends_on_id"] for r in rows],
                    "items": items, "total": len(items)}

    # ------------------------------------------------------------------
    # State transitions and history
    # ------------------------------------------------------------------
    def transition_experiment(self, actor_id: Optional[str],
                              experiment_id: str, to_state: str,
                              reason: Optional[str] = None) -> Dict[str, Any]:
        if (not isinstance(to_state, str)
                or to_state not in EXPERIMENT_STATES):
            raise ValidationError(
                "to_state must be one of: " + ", ".join(EXPERIMENT_STATES))
        reason_text = self._experiment_transition_reason(reason)
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            row = self._experiment_row(conn, experiment_id)
            if row is None:
                raise NotFoundError("experiment not found")
            current = row["state"]
            cancel = to_state == "cancelled"
            retry = current == "failed" and to_state == "queued"
            minimum_role = "admin" if (cancel or retry) else "contributor"
            project = self._require_project_role(
                conn, row["project_id"], actor["id"], minimum_role)
            if row["archived_at"] is not None:
                raise ValidationError(
                    "archived experiment cannot change state")
            if to_state not in EXPERIMENT_TRANSITIONS.get(current, ()):
                raise ValidationError(
                    "transition from %r to %r is not allowed"
                    % (current, to_state))
            if cancel or retry:
                action = "cancel an experiment" if cancel else (
                    "retry a failed experiment")
                if len("".join((reason_text or "").split())) < 3:
                    raise ValidationError(
                        "a reason of at least 3 non-space characters is "
                        "required to " + action)
            if to_state == "queued":
                deps = conn.execute(
                    "SELECT d.depends_on_id, e.state "
                    "FROM experiment_dependencies d "
                    "LEFT JOIN experiments e ON e.id = d.depends_on_id "
                    "WHERE d.experiment_id = ? "
                    "ORDER BY d.depends_on_id ASC",
                    (experiment_id,)).fetchall()
                unfinished = [
                    (r["depends_on_id"], r["state"]) for r in deps
                    if r["state"] != "completed"]
                if unfinished:
                    dep_id, dep_state = unfinished[0]
                    raise ValidationError(
                        "cannot queue experiment: dependency %s is not "
                        "completed (state %s)"
                        % (dep_id, dep_state if dep_state is not None
                           else "missing"))
            now = self.now_iso()
            cur = conn.execute(
                "UPDATE experiments SET state = ?, updated_at = ?, "
                "version = version + 1 WHERE id = ? AND version = ?",
                (to_state, now, row["id"], int(row["version"])))
            if cur.rowcount == 0:
                raise VersionConflictError(
                    "experiment was modified by another update",
                    details={"current_version": int(row["version"])})
            event_id = self.new_id()
            conn.execute(
                "INSERT INTO experiment_state_events(id, experiment_id, "
                "from_state, to_state, actor_id, reason, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (event_id, row["id"], current, to_state, actor["id"],
                 reason_text, now))
            self._activity(
                conn, actor["id"], "experiment.transitioned",
                project_id=project["id"], org_id=project["org_id"],
                target_type="experiment", target_id=row["id"],
                summary="transitioned experiment from %s to %s"
                        % (current, to_state),
                metadata={"from_state": current, "to_state": to_state,
                          "reason": reason_text, "event_id": event_id})
            return self._experiment_dict(
                self._experiment_row(conn, row["id"]))

    def list_experiment_state_events(self, actor_id: Optional[str],
                                     experiment_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._experiment_row(conn, experiment_id)
            if row is None:
                raise NotFoundError("experiment not found")
            self._require_project_role(
                conn, row["project_id"], actor_id, "viewer")
            rows = conn.execute(
                "SELECT * FROM experiment_state_events "
                "WHERE experiment_id = ? "
                "ORDER BY created_at ASC, rowid ASC",
                (row["id"],)).fetchall()
            items = [{
                "id": r["id"],
                "experiment_id": r["experiment_id"],
                "from_state": r["from_state"],
                "to_state": r["to_state"],
                "actor_id": r["actor_id"],
                "reason": r["reason"],
                "created_at": r["created_at"],
            } for r in rows]
            return {"experiment_id": row["id"], "items": items,
                    "total": len(items)}

    # ------------------------------------------------------------------
    # Archive
    # ------------------------------------------------------------------
    def archive_experiment(self, actor_id: Optional[str],
                           experiment_id: str,
                           reason: Optional[str] = None) -> Dict[str, Any]:
        cleaned = self._experiment_required_reason(
            reason, "archive an experiment")
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            row = self._experiment_row(conn, experiment_id)
            if row is None:
                raise NotFoundError("experiment not found")
            project = self._require_project_role(
                conn, row["project_id"], actor["id"], "admin")
            if row["archived_at"] is not None:
                return self._experiment_dict(row)
            now = self.now_iso()
            conn.execute(
                "UPDATE experiments SET archived_at = ?, updated_at = ?, "
                "version = version + 1 WHERE id = ?",
                (now, now, row["id"]))
            self._activity(
                conn, actor["id"], "experiment.archived",
                project_id=project["id"], org_id=project["org_id"],
                target_type="experiment", target_id=row["id"],
                summary="archived experiment: " + row["title"],
                metadata={"experiment_id": row["id"], "reason": cleaned})
            return self._experiment_dict(
                self._experiment_row(conn, row["id"]))

    # ------------------------------------------------------------------
    # Execution runs (Phase 14 package C)
    # Finished runs are immutable. There is no update or delete method.
    # ------------------------------------------------------------------
    def _experiment_run_row(self, conn: Any, run_id: str) -> Any:
        return conn.execute(
            "SELECT * FROM experiment_runs WHERE id = ?", (run_id,)
        ).fetchone()

    def _experiment_run_dict(self, row: Any) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "experiment_id": row["experiment_id"],
            "run_number": int(row["run_number"]),
            "adapter_id": row["adapter_id"],
            "adapter_version": row["adapter_version"],
            "execution_mode": row["execution_mode"],
            "status": row["status"],
            "started_at": row["started_at"],
            "finished_at": row["finished_at"],
            "duration_ms": (int(row["duration_ms"])
                            if row["duration_ms"] is not None else None),
            "seed": int(row["seed"]),
            "inputs": self._json_load(row["inputs_json"], {}),
            "parameters": self._json_load(row["parameters_json"], {}),
            "config_fingerprint": row["config_fingerprint"],
            "output": self._json_load(row["output_json"], {}),
            "metrics": self._json_load(row["metrics_json"], {}),
            "warnings": self._json_load(row["warnings_json"], []),
            "error": self._json_load(row["error_json"], None),
            "parent_run_id": row["parent_run_id"],
            "created_by": row["created_by"],
            "real_world_claim": bool(row["real_world_claim"]),
        }

    @staticmethod
    def _execute_adapter_with_timeout(
            adapter: Any, request: ExecutionRequest
    ) -> Tuple[ExecutionOutcome, int, bool]:
        """Run the adapter in a daemon thread with a join timeout.

        A Python thread cannot be killed. On timeout the worker may keep
        running; it is a daemon thread and its result is discarded.
        """
        box: Dict[str, Any] = {}

        def worker() -> None:
            try:
                box["outcome"] = adapter.execute(request)
            except BaseException as exc:  # noqa: BLE001 - stored on the run
                box["error"] = exc

        thread = threading.Thread(
            target=worker, name="chaosmind-experiment-adapter", daemon=True)
        started = time.perf_counter()
        thread.start()
        thread.join(float(request.timeout_seconds))
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        try:
            deterministic = bool(
                adapter.capabilities().get("deterministic", False))
        except Exception:
            deterministic = False
        if thread.is_alive():
            outcome = ExecutionOutcome(
                status="failed", output={}, metrics={}, warnings=[],
                error={"code": "timeout", "type": "TimeoutError",
                       "message": "execution timed out after %s seconds"
                                  % request.timeout_seconds},
                adapter_id=adapter.adapter_id,
                adapter_version=adapter.adapter_version,
                duration_ms=elapsed_ms, deterministic=deterministic)
            return outcome, elapsed_ms, True
        if "error" in box:
            exc = box["error"]
            outcome = ExecutionOutcome(
                status="failed", output={}, metrics={}, warnings=[],
                error={
                    "code": getattr(exc, "code", "adapter_error")
                            or "adapter_error",
                    "type": type(exc).__name__, "message": str(exc)},
                adapter_id=adapter.adapter_id,
                adapter_version=adapter.adapter_version,
                duration_ms=elapsed_ms, deterministic=deterministic)
            return outcome, elapsed_ms, False
        outcome = box.get("outcome")
        if not isinstance(outcome, ExecutionOutcome):
            outcome = ExecutionOutcome(
                status="failed", output={}, metrics={}, warnings=[],
                error={"code": "invalid_outcome",
                       "type": "InvalidOutcome",
                       "message": "adapter returned no ExecutionOutcome"},
                adapter_id=adapter.adapter_id,
                adapter_version=adapter.adapter_version,
                duration_ms=elapsed_ms, deterministic=False)
        return outcome, elapsed_ms, False

    def start_experiment_run(
            self, actor_id: Optional[str], experiment_id: str,
            adapter_id: Optional[str] = None,
            timeout_seconds: Optional[float] = None,
            parent_run_id: Optional[str] = None) -> Dict[str, Any]:
        if timeout_seconds is not None:
            if (isinstance(timeout_seconds, bool)
                    or not isinstance(timeout_seconds, (int, float))):
                raise ValidationError(
                    "timeout_seconds must be a positive number")
            if (not math.isfinite(float(timeout_seconds))
                    or float(timeout_seconds) <= 0.0):
                raise ValidationError(
                    "timeout_seconds must be a positive number")
        clamp_warnings: List[str] = []
        if timeout_seconds is None:
            effective_timeout = float(DEFAULT_TIMEOUT_SECONDS)
        else:
            effective_timeout = float(timeout_seconds)
            if effective_timeout > MAX_TIMEOUT_SECONDS:
                effective_timeout = float(MAX_TIMEOUT_SECONDS)
                clamp_warnings.append(
                    "timeout clamped to %d seconds" % MAX_TIMEOUT_SECONDS)
        with self.db.transaction() as conn:
            actor = self._require_actor(conn, actor_id)
            row = self._experiment_row(conn, experiment_id)
            if row is None:
                raise NotFoundError("experiment not found")
            project = self._require_project_role(
                conn, row["project_id"], actor["id"], "contributor")
            if row["archived_at"] is not None:
                raise ValidationError(
                    "archived experiment cannot start a run")
            initial_state = row["state"]
            if initial_state not in ("planned", "failed"):
                raise ValidationError(
                    "experiment must be in planned or failed state to start "
                    "a run (state %s)" % initial_state)
            mode = row["execution_mode"]
            if mode == "external":
                raise ValidationError(
                    "no external adapter is installed for execution_mode "
                    "'external'")
            if mode not in ("simulated", "automated"):
                raise ValidationError(
                    "no execution adapter supports execution_mode %r" % mode)
            if adapter_id is None:
                default_id = ("deterministic_simulation"
                              if mode == "simulated" else "solver_workflow")
                adapter = get_adapter(default_id)
            else:
                adapter = get_adapter(adapter_id)
            if mode not in adapter.supported_modes:
                raise ValidationError(
                    "adapter %s does not support execution_mode %r"
                    % (adapter.adapter_id, mode))
            for field_name, label in (("inputs_json", "inputs"),
                                      ("parameters_json", "parameters")):
                encoded = (row[field_name] or "{}").encode("utf-8")
                if len(encoded) > MAX_INPUT_BYTES:
                    raise ValidationError(
                        label + " exceed the 64 KB limit")
            if parent_run_id is not None:
                parent = self._experiment_run_row(conn, parent_run_id)
                if (parent is None
                        or parent["experiment_id"] != experiment_id):
                    raise NotFoundError("parent experiment run not found")
            max_row = conn.execute(
                "SELECT COALESCE(MAX(run_number), 0) AS n "
                "FROM experiment_runs WHERE experiment_id = ?",
                (experiment_id,)).fetchone()
            run_number = int(max_row["n"]) + 1
            inputs_obj = self._json_load(row["inputs_json"], {})
            parameters_obj = self._json_load(row["parameters_json"], {})
            metrics_obj = self._json_load(row["metrics_json"], [])
            fingerprint = row["config_fingerprint"] or \
                self._experiment_fingerprint(inputs_obj, parameters_obj)
            seed = derive_seed(fingerprint, run_number)
            actor_id_value = actor["id"]
            project_id_value = project["id"]
            org_id_value = project["org_id"]
        if initial_state == "planned":
            self.transition_experiment(actor_id_value, experiment_id, "queued")
        else:
            self.transition_experiment(
                actor_id_value, experiment_id, "queued",
                reason="start experiment run")
        self.transition_experiment(actor_id_value, experiment_id, "running")
        run_id = self.new_id()
        started_at = self.now_iso()
        with self.db.transaction() as conn:
            conn.execute(
                "INSERT INTO experiment_runs (id, experiment_id, "
                "run_number, adapter_id, adapter_version, execution_mode, "
                "status, started_at, finished_at, duration_ms, seed, "
                "inputs_json, parameters_json, config_fingerprint, "
                "output_json, metrics_json, warnings_json, error_json, "
                "parent_run_id, created_by, real_world_claim) VALUES "
                "(?, ?, ?, ?, ?, ?, 'running', ?, NULL, NULL, ?, ?, ?, ?, "
                "'{}', '{}', '[]', NULL, ?, ?, 0)",
                (run_id, experiment_id, run_number, adapter.adapter_id,
                 adapter.adapter_version, mode, started_at, seed,
                 self._experiment_json_text(inputs_obj),
                 self._experiment_json_text(parameters_obj), fingerprint,
                 parent_run_id, actor_id_value))
            self._activity(
                conn, actor_id_value, "experiment.run_started",
                project_id=project_id_value, org_id=org_id_value,
                target_type="experiment_run", target_id=run_id,
                summary="started experiment run",
                metadata={"experiment_id": experiment_id, "run_id": run_id,
                          "run_number": run_number,
                          "adapter_id": adapter.adapter_id,
                          "execution_mode": mode, "seed": seed})
        request = ExecutionRequest(
            experiment_id=experiment_id, inputs=inputs_obj,
            parameters=parameters_obj, metrics=metrics_obj,
            timeout_seconds=effective_timeout, seed=seed,
            execution_mode=mode)
        outcome, elapsed_ms, timed_out = self._execute_adapter_with_timeout(
            adapter, request)
        warnings = list(clamp_warnings)
        if timed_out:
            run_status = "timeout"
            warnings.append(
                "execution timed out; the daemon worker thread cannot be "
                "killed and its result is discarded")
        else:
            warnings.extend(list(outcome.warnings or []))
            run_status = ("completed" if outcome.status == "completed"
                          else "failed")
        duration_ms = (elapsed_ms if timed_out
                       else int(outcome.duration_ms)
                       if outcome.duration_ms is not None else elapsed_ms)
        finished_at = self.now_iso()
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE experiment_runs SET status = ?, finished_at = ?, "
                "duration_ms = ?, output_json = ?, metrics_json = ?, "
                "warnings_json = ?, error_json = ? WHERE id = ?",
                (run_status, finished_at, duration_ms,
                 self._experiment_json_text(outcome.output or {}),
                 self._experiment_json_text(outcome.metrics or {}),
                 self._experiment_json_text(warnings),
                 (self._experiment_json_text(outcome.error)
                  if outcome.error is not None else None), run_id))
            finish_action = ("experiment.run_completed"
                             if run_status == "completed"
                             else "experiment.run_failed")
            self._activity(
                conn, actor_id_value, finish_action,
                project_id=project_id_value, org_id=org_id_value,
                target_type="experiment_run", target_id=run_id,
                summary="experiment run finished with status " + run_status,
                metadata={"experiment_id": experiment_id, "run_id": run_id,
                          "run_number": run_number, "status": run_status,
                          "duration_ms": duration_ms})
        if run_status == "completed":
            self.transition_experiment(
                actor_id_value, experiment_id, "completed")
        else:
            reason = ("execution timed out" if run_status == "timeout"
                      else "execution failed")
            self.transition_experiment(
                actor_id_value, experiment_id, "failed", reason=reason)
        with self.db.transaction() as conn:
            return self._experiment_run_dict(
                self._experiment_run_row(conn, run_id))

    def list_experiment_runs(self, actor_id: Optional[str],
                             experiment_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            exp = self._experiment_row(conn, experiment_id)
            if exp is None:
                raise NotFoundError("experiment not found")
            self._require_project_role(
                conn, exp["project_id"], actor_id, "viewer")
            rows = conn.execute(
                "SELECT * FROM experiment_runs WHERE experiment_id = ? "
                "ORDER BY run_number ASC", (experiment_id,)).fetchall()
            items = [self._experiment_run_dict(r) for r in rows]
            return {"experiment_id": experiment_id, "items": items,
                    "total": len(items)}

    def get_experiment_run(self, actor_id: Optional[str],
                           run_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._experiment_run_row(conn, run_id)
            if row is None:
                raise NotFoundError("experiment run not found")
            exp = self._experiment_row(conn, row["experiment_id"])
            if exp is None:
                raise NotFoundError("experiment run not found")
            self._require_project_role(
                conn, exp["project_id"], actor_id, "viewer")
            return self._experiment_run_dict(row)

    def get_latest_experiment_run(self, actor_id: Optional[str],
                                  experiment_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            exp = self._experiment_row(conn, experiment_id)
            if exp is None:
                raise NotFoundError("experiment not found")
            self._require_project_role(
                conn, exp["project_id"], actor_id, "viewer")
            row = conn.execute(
                "SELECT * FROM experiment_runs WHERE experiment_id = ? "
                "ORDER BY run_number DESC LIMIT 1",
                (experiment_id,)).fetchone()
            if row is None:
                raise NotFoundError("no experiment runs found")
            return self._experiment_run_dict(row)
