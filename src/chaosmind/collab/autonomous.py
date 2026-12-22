"""Autonomous investigation intelligence.

This module adds a persistent investigation lifecycle, structured problem
formalization, hypothesis and evidence-gap management, planning, bounded
execution, approvals, model-assisted advisory steps and reproducible reports.
It reuses the existing collaborative investigation runner instead of creating
a separate execution engine.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from .errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    PlatformError,
    ValidationError,
)
from .security import clean_text

AUTONOMOUS_STATUSES = (
    "draft", "ready", "running", "paused", "awaiting_approval",
    "completed", "failed", "cancelled",
)
RISK_LEVELS = ("safe_analysis", "bounded_experiment", "approval_required", "prohibited")
APPROVAL_STATUSES = ("pending", "approved", "rejected", "expired")


class AutonomousMixin:

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    def _autonomous_row(self, conn: Any, investigation_id: str) -> Any:
        return conn.execute(
            "SELECT * FROM autonomous_investigations WHERE id = ?",
            (investigation_id,),
        ).fetchone()

    def _json_load(self, value: Any, default: Any) -> Any:
        if value is None:
            return default
        try:
            return json.loads(value)
        except (TypeError, ValueError):
            return default

    def _autonomous_dict(self, conn: Any, row: Any) -> Dict[str, Any]:
        project = self._project_row(conn, row["project_id"]) if row["project_id"] else None
        org = self._org_row(conn, row["org_id"]) if row["org_id"] else None
        return {
            "id": row["id"],
            "project": ({"id": project["id"], "slug": project["slug"], "name": project["name"]}
                        if project else None),
            "organization": ({"id": org["id"], "slug": org["slug"], "name": org["name"]}
                             if org else None),
            "title": row["title"],
            "problem_statement": row["problem_statement"],
            "domain": row["domain"],
            "status": row["status"],
            "config": self._json_load(row["config_json"], {}),
            "problem_spec": self._json_load(row["problem_spec_json"], {}),
            "hypotheses": self._json_load(row["hypotheses_json"], []),
            "evidence_gaps": self._json_load(row["gaps_json"], []),
            "plan": self._json_load(row["plan_json"], []),
            "execution_history": self._json_load(row["execution_json"], []),
            "report": self._json_load(row["report_json"], {}),
            "budget": row["budget"],
            "max_steps": row["max_steps"],
            "steps_executed": row["steps_executed"],
            "created_by": self._user_brief(conn, row["created_by"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "started_at": row["started_at"],
            "completed_at": row["completed_at"],
            "error": row["error"],
        }

    def _autonomous_permission(self, conn: Any, row: Any, actor_id: Optional[str],
                               minimum: str = "viewer") -> None:
        if row["project_id"]:
            self._require_project_role(conn, row["project_id"], actor_id, minimum)
        elif row["org_id"]:
            role = "admin" if minimum in ("contributor", "admin") else "viewer"
            self._require_org_role(conn, row["org_id"], actor_id, role)
        else:
            if actor_id is None:
                raise ForbiddenError("authentication is required")

    def _transition(self, current: str, new: str) -> None:
        allowed = {
            "draft": {"ready", "awaiting_approval", "cancelled"},
            "ready": {"running", "awaiting_approval", "cancelled"},
            "running": {"paused", "awaiting_approval", "completed", "failed", "cancelled"},
            "paused": {"running", "cancelled"},
            "awaiting_approval": {"running", "cancelled"},
            "completed": set(),
            "failed": set(),
            "cancelled": set(),
        }
        if new not in allowed.get(current, set()):
            raise ConflictError("invalid investigation state transition: %s to %s"
                                % (current, new))

    def _now(self) -> str:
        return self.now_iso()

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    def create_autonomous_investigation(
            self, actor_id: Optional[str],
            title: str, problem_statement: str,
            project_reference: Optional[str] = None,
            org_reference: Optional[str] = None,
            execution_project_reference: Optional[str] = None,
            domain: str = "engineering",
            objectives: Optional[List[str]] = None,
            constraints: Optional[List[str]] = None,
            variables: Optional[List[Dict[str, Any]]] = None,
            max_steps: int = 5, budget: float = 10.0,
            model_adapter: Optional[str] = None) -> Dict[str, Any]:
        title = clean_text(title, "title", max_length=200)
        problem_statement = clean_text(problem_statement, "problem_statement",
                                      max_length=20000)
        if len(title) < 2:
            raise ValidationError("investigation title is too short")
        if len(problem_statement) < 10:
            raise ValidationError("problem statement is too short")
        if not isinstance(max_steps, int) or isinstance(max_steps, bool) or max_steps < 1 or max_steps > 100:
            raise ValidationError("max_steps must be between 1 and 100")
        if not isinstance(budget, (int, float)) or isinstance(budget, bool) or budget < 0:
            raise ValidationError("budget must be a non-negative number")
        objectives = list(objectives or [])
        constraints = list(constraints or [])
        variables = list(variables or [])
        with self.db.transaction() as conn:
            project_id = None
            org_id = None
            if project_reference is not None:
                project = self._require_project_role(conn, project_reference, actor_id, "contributor")
                project_id = project["id"]
                org_id = project["org_id"]
            elif org_reference is not None:
                org = self._require_org_role(conn, org_reference, actor_id, "admin")
                org_id = org["id"]
            else:
                raise ValidationError("project or organization is required")
            execution_project_id = None
            if execution_project_reference is not None:
                eproject = self._require_project_role(conn, execution_project_reference, actor_id, "contributor")
                execution_project_id = eproject["id"]
            investigation_id = self.new_id()
            now = self.now_iso()
            config = {
                "domain": domain, "objectives": objectives,
                "constraints": constraints, "variables": variables,
                "model_adapter": model_adapter, "max_steps": max_steps,
                "budget": budget,
                "execution_project_id": (execution_project_id if execution_project_id is not None
                                         else project_id),
            }
            conn.execute(
                "INSERT INTO autonomous_investigations("
                "id, project_id, org_id, title, problem_statement, domain, status, "
                "config_json, problem_spec_json, hypotheses_json, gaps_json, plan_json, "
                "execution_json, report_json, budget, max_steps, steps_executed, "
                "created_by, created_at, updated_at, started_at, completed_at, error) "
                "VALUES (?, ?, ?, ?, ?, ?, 'draft', ?, '{}', '[]', '[]', '[]', '[]', "
                "'{}', ?, ?, 0, ?, ?, ?, NULL, NULL, NULL)",
                (investigation_id, project_id, org_id, title, problem_statement,
                 domain, json.dumps(config), budget, max_steps, actor_id, now, now),
            )
            self._activity(conn, actor_id, "autonomous_investigation.created",
                           project_id=project_id, org_id=org_id,
                           target_type="autonomous_investigation",
                           target_id=investigation_id,
                           summary="created autonomous investigation: " + title)
            row = conn.execute(
                "SELECT * FROM autonomous_investigations WHERE id = ?", (investigation_id,)).fetchone()
            return self._autonomous_dict(conn, row)

    def list_autonomous_investigations(self, actor_id: Optional[str],
                                      project_reference: Optional[str] = None,
                                      org_reference: Optional[str] = None) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            if project_reference is not None:
                project = self._require_project_view(conn, project_reference, actor_id)
                rows = conn.execute(
                    "SELECT * FROM autonomous_investigations WHERE project_id = ? ORDER BY created_at DESC",
                    (project["id"],),
                ).fetchall()
            elif org_reference is not None:
                org = self._require_org_role(conn, org_reference, actor_id, "viewer")
                rows = conn.execute(
                    "SELECT * FROM autonomous_investigations WHERE org_id = ? ORDER BY created_at DESC",
                    (org["id"],),
                ).fetchall()
            else:
                rows = []
                # only investigations in accessible projects/orgs
                project_rows = conn.execute("SELECT id FROM projects").fetchall()
                for prow in project_rows:
                    try:
                        self._require_project_view(conn, prow["id"], actor_id)
                    except Exception:
                        continue
                    rows.extend(conn.execute(
                        "SELECT * FROM autonomous_investigations WHERE project_id = ?",
                        (prow["id"],),
                    ).fetchall())
                org_rows = conn.execute("SELECT id FROM organizations").fetchall()
                for orow in org_rows:
                    try:
                        self._require_org_role(conn, orow["id"], actor_id, "viewer")
                    except Exception:
                        continue
                    rows.extend(conn.execute(
                        "SELECT * FROM autonomous_investigations WHERE org_id = ? AND project_id IS NULL",
                        (orow["id"],),
                    ).fetchall())
            items = []
            for row in rows:
                try:
                    self._autonomous_permission(conn, row, actor_id, "viewer")
                except Exception:
                    continue
                items.append(self._autonomous_dict(conn, row))
            return {"investigations": items}

    def get_autonomous_investigation(self, actor_id: Optional[str],
                                    investigation_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._autonomous_row(conn, investigation_id)
            if row is None:
                raise NotFoundError("autonomous investigation not found")
            self._autonomous_permission(conn, row, actor_id, "viewer")
            return self._autonomous_dict(conn, row)

    def formalize_problem(self, actor_id: Optional[str],
                          investigation_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._autonomous_row(conn, investigation_id)
            if row is None:
                raise NotFoundError("autonomous investigation not found")
            self._autonomous_permission(conn, row, actor_id, "contributor")
            current = row["status"]
            if current == "draft":
                self._transition(current, "ready")
            elif current not in ("draft", "ready"):
                raise ConflictError("problem can only be formalized in draft or ready state")
            config = self._json_load(row["config_json"], {})
            variables = config.get("variables") or []
            objectives = config.get("objectives") or []
            constraints = config.get("constraints") or []
            missing = []
            if not variables:
                missing.append("No variables were provided; optimization bounds are unknown.")
            if not objectives:
                missing.append("No objectives were provided; success cannot be measured.")
            if not constraints:
                missing.append("No constraints were provided; feasibility cannot be checked.")
            if len((row["problem_statement"] or "").split()) < 5:
                missing.append("Problem statement is very short.")
            spec = {
                "title": row["title"],
                "problem_statement": row["problem_statement"],
                "domain": row["domain"],
                "objectives": objectives,
                "constraints": constraints,
                "variables": variables,
                "assumptions": [],
                "unknowns": missing,
                "missing_information": missing,
                "validated": False,
            }
            now = self.now_iso()
            conn.execute(
                "UPDATE autonomous_investigations SET status='ready', problem_spec_json=?, "
                "updated_at=? WHERE id=?",
                (json.dumps(spec), now, investigation_id),
            )
            self._activity(conn, actor_id, "autonomous.problem_formalized",
                           project_id=row["project_id"], org_id=row["org_id"],
                           target_type="autonomous_investigation",
                           target_id=investigation_id,
                           summary="formalized problem")
            updated = conn.execute(
                "SELECT * FROM autonomous_investigations WHERE id=?", (investigation_id,)).fetchone()
            return self._autonomous_dict(conn, updated)

    def generate_hypotheses(self, actor_id: Optional[str],
                            investigation_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._autonomous_row(conn, investigation_id)
            if row is None:
                raise NotFoundError("autonomous investigation not found")
            self._autonomous_permission(conn, row, actor_id, "contributor")
            if row["status"] not in ("ready", "running", "paused"):
                raise ConflictError("hypotheses can only be generated in ready, running or paused state")
            spec = self._json_load(row["problem_spec_json"], {})
            objectives = spec.get("objectives") or []
            primary = objectives[0] if objectives else "the stated objective"
            hypotheses = [
                {
                    "id": self.new_id(),
                    "statement": "The best outcome is achieved by optimizing the stated variables for %s." % primary,
                    "status": "active",
                    "supporting_evidence": [],
                    "contradicting_evidence": [],
                    "revision": 1,
                    "ai_generated": False,
                    "provenance": "deterministic baseline",
                },
                {
                    "id": self.new_id(),
                    "statement": "An alternative explanation is that one or more assumptions or constraints are incorrect.",
                    "status": "active",
                    "supporting_evidence": [],
                    "contradicting_evidence": [],
                    "revision": 1,
                    "ai_generated": False,
                    "provenance": "deterministic alternative",
                },
                {
                    "id": self.new_id(),
                    "statement": "The available evidence may be insufficient or noisy, so the first two hypotheses cannot yet be distinguished.",
                    "status": "active",
                    "supporting_evidence": [],
                    "contradicting_evidence": [],
                    "revision": 1,
                    "ai_generated": False,
                    "provenance": "deterministic uncertainty",
                },
            ]
            now = self.now_iso()
            conn.execute(
                "UPDATE autonomous_investigations SET hypotheses_json=?, updated_at=? WHERE id=?",
                (json.dumps(hypotheses), now, investigation_id),
            )
            self._activity(conn, actor_id, "autonomous.hypotheses_generated",
                           project_id=row["project_id"], org_id=row["org_id"],
                           target_type="autonomous_investigation",
                           target_id=investigation_id,
                           summary="generated %d hypotheses" % len(hypotheses))
            updated = conn.execute(
                "SELECT * FROM autonomous_investigations WHERE id=?", (investigation_id,)).fetchone()
            return self._autonomous_dict(conn, updated)

    def analyze_evidence_gaps(self, actor_id: Optional[str],
                              investigation_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._autonomous_row(conn, investigation_id)
            if row is None:
                raise NotFoundError("autonomous investigation not found")
            self._autonomous_permission(conn, row, actor_id, "contributor")
            if row["status"] not in ("ready", "running", "paused"):
                raise ConflictError("evidence gaps can only be analyzed in ready, running or paused state")
            spec = self._json_load(row["problem_spec_json"], {})
            hypotheses = self._json_load(row["hypotheses_json"], [])
            gaps = []
            priority = 1
            for missing in spec.get("missing_information", []):
                gaps.append({
                    "id": self.new_id(),
                    "description": missing,
                    "reason": "This missing information prevents validating the investigation objectives.",
                    "priority": priority,
                    "related_hypothesis_ids": [h["id"] for h in hypotheses],
                })
                priority += 1
            if not spec.get("variables"):
                gaps.append({
                    "id": self.new_id(),
                    "description": "No variable bounds or candidate values are available.",
                    "reason": "Without variables, experiments cannot be configured.",
                    "priority": priority,
                    "related_hypothesis_ids": [h["id"] for h in hypotheses],
                })
                priority += 1
            if not hypotheses:
                gaps.append({
                    "id": self.new_id(),
                    "description": "No competing hypotheses have been generated.",
                    "reason": "The investigation cannot distinguish explanations without hypotheses.",
                    "priority": priority,
                    "related_hypothesis_ids": [],
                })
            gaps.sort(key=lambda g: g["priority"])
            now = self.now_iso()
            conn.execute(
                "UPDATE autonomous_investigations SET gaps_json=?, updated_at=? WHERE id=?",
                (json.dumps(gaps), now, investigation_id),
            )
            self._activity(conn, actor_id, "autonomous.gaps_analyzed",
                           project_id=row["project_id"], org_id=row["org_id"],
                           target_type="autonomous_investigation",
                           target_id=investigation_id,
                           summary="identified %d evidence gaps" % len(gaps))
            updated = conn.execute(
                "SELECT * FROM autonomous_investigations WHERE id=?", (investigation_id,)).fetchone()
            return self._autonomous_dict(conn, updated)

    def plan_investigation(self, actor_id: Optional[str],
                           investigation_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._autonomous_row(conn, investigation_id)
            if row is None:
                raise NotFoundError("autonomous investigation not found")
            self._autonomous_permission(conn, row, actor_id, "contributor")
            if row["status"] not in ("ready", "running", "paused"):
                raise ConflictError("planning requires ready, running or paused state")
            spec = self._json_load(row["problem_spec_json"], {})
            hypotheses = self._json_load(row["hypotheses_json"], [])
            gaps = self._json_load(row["gaps_json"], [])
            steps = [
                {"id": self.new_id(), "name": "formalize_problem",
                 "description": "Formalize the problem statement and constraints.",
                 "inputs": ["problem_statement"], "outputs": ["problem_spec"],
                 "success_criteria": "Structured problem specification exists.",
                 "dependencies": [], "resource_estimate": "low",
                 "executable": True, "status": "completed"},
                {"id": self.new_id(), "name": "generate_hypotheses",
                 "description": "Generate competing hypotheses.",
                 "inputs": ["problem_spec"], "outputs": ["hypotheses"],
                 "success_criteria": "At least two hypotheses exist.",
                 "dependencies": ["formalize_problem"], "resource_estimate": "low",
                 "executable": True,
                 "status": "completed" if hypotheses else "pending"},
                {"id": self.new_id(), "name": "analyze_evidence_gaps",
                 "description": "Identify missing evidence.",
                 "inputs": ["hypotheses"], "outputs": ["evidence_gaps"],
                 "success_criteria": "Evidence gaps are prioritized.",
                 "dependencies": ["generate_hypotheses"], "resource_estimate": "low",
                 "executable": True,
                 "status": "completed" if gaps else "pending"},
                {"id": self.new_id(), "name": "run_bounded_experiment",
                 "description": "Run one bounded INQORIS investigation experiment.",
                 "inputs": ["problem_spec", "hypotheses"], "outputs": ["experiment_result"],
                 "success_criteria": "Experiment completes or is explicitly skipped.",
                 "dependencies": ["analyze_evidence_gaps"], "resource_estimate": "medium",
                 "executable": bool(row["project_id"]), "status": "pending"},
                {"id": self.new_id(), "name": "evaluate_and_update",
                 "description": "Evaluate evidence against hypotheses and update assessments.",
                 "inputs": ["experiment_result"], "outputs": ["updated_hypotheses"],
                 "success_criteria": "Hypothesis statuses are updated.",
                 "dependencies": ["run_bounded_experiment"], "resource_estimate": "low",
                 "executable": True, "status": "pending"},
                {"id": self.new_id(), "name": "report",
                 "description": "Produce a reproducible investigation report.",
                 "inputs": ["all"], "outputs": ["report"],
                 "success_criteria": "Report contains conclusions and limitations.",
                 "dependencies": ["evaluate_and_update"], "resource_estimate": "low",
                 "executable": True, "status": "pending"},
            ]
            now = self.now_iso()
            conn.execute(
                "UPDATE autonomous_investigations SET plan_json=?, updated_at=? WHERE id=?",
                (json.dumps(steps), now, investigation_id),
            )
            self._activity(conn, actor_id, "autonomous.plan_created",
                           project_id=row["project_id"], org_id=row["org_id"],
                           target_type="autonomous_investigation",
                           target_id=investigation_id,
                           summary="created %d-step plan" % len(steps))
            updated = conn.execute(
                "SELECT * FROM autonomous_investigations WHERE id=?", (investigation_id,)).fetchone()
            return self._autonomous_dict(conn, updated)

    def _set_status(self, conn: Any, investigation_id: str, new_status: str,
                    error: Optional[str] = None) -> None:
        row = self._autonomous_row(conn, investigation_id)
        if row is None:
            raise NotFoundError("autonomous investigation not found")
        self._transition(row["status"], new_status)
        now = self.now_iso()
        completed_at = now if new_status in ("completed", "failed", "cancelled") else row["completed_at"]
        started_at = row["started_at"] if row["started_at"] else (now if new_status == "running" else None)
        conn.execute(
            "UPDATE autonomous_investigations SET status=?, updated_at=?, "
            "started_at=?, completed_at=?, error=? WHERE id=?",
            (new_status, now, started_at, completed_at, error, investigation_id),
        )

    def start_investigation(self, actor_id: Optional[str],
                            investigation_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._autonomous_row(conn, investigation_id)
            if row is None:
                raise NotFoundError("autonomous investigation not found")
            self._autonomous_permission(conn, row, actor_id, "contributor")
            self._set_status(conn, investigation_id, "running")
            self._activity(conn, actor_id, "autonomous.started",
                           project_id=row["project_id"], org_id=row["org_id"],
                           target_type="autonomous_investigation",
                           target_id=investigation_id, summary="started investigation")
            updated = conn.execute(
                "SELECT * FROM autonomous_investigations WHERE id=?", (investigation_id,)).fetchone()
            return self._autonomous_dict(conn, updated)

    def pause_investigation(self, actor_id: Optional[str],
                            investigation_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._autonomous_row(conn, investigation_id)
            if row is None:
                raise NotFoundError("autonomous investigation not found")
            self._autonomous_permission(conn, row, actor_id, "contributor")
            self._set_status(conn, investigation_id, "paused")
            updated = conn.execute(
                "SELECT * FROM autonomous_investigations WHERE id=?", (investigation_id,)).fetchone()
            return self._autonomous_dict(conn, updated)

    def resume_investigation(self, actor_id: Optional[str],
                             investigation_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._autonomous_row(conn, investigation_id)
            if row is None:
                raise NotFoundError("autonomous investigation not found")
            self._autonomous_permission(conn, row, actor_id, "contributor")
            self._set_status(conn, investigation_id, "running")
            updated = conn.execute(
                "SELECT * FROM autonomous_investigations WHERE id=?", (investigation_id,)).fetchone()
            return self._autonomous_dict(conn, updated)

    def cancel_investigation(self, actor_id: Optional[str],
                             investigation_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._autonomous_row(conn, investigation_id)
            if row is None:
                raise NotFoundError("autonomous investigation not found")
            self._autonomous_permission(conn, row, actor_id, "contributor")
            self._set_status(conn, investigation_id, "cancelled")
            updated = conn.execute(
                "SELECT * FROM autonomous_investigations WHERE id=?", (investigation_id,)).fetchone()
            return self._autonomous_dict(conn, updated)

    def _risk_for_step(self, step: Dict[str, Any]) -> str:
        if step["name"] == "run_bounded_experiment":
            return "bounded_experiment"
        return "safe_analysis"

    def request_approval(self, actor_id: Optional[str],
                         investigation_id: str, action: str,
                         risk_level: str = "approval_required",
                         reason: str = "", expires_in: int = 3600) -> Dict[str, Any]:
        if risk_level not in RISK_LEVELS:
            raise ValidationError("invalid risk level")
        if risk_level == "prohibited":
            raise ValidationError("prohibited actions cannot be approved")
        with self.db.transaction() as conn:
            row = self._autonomous_row(conn, investigation_id)
            if row is None:
                raise NotFoundError("autonomous investigation not found")
            self._autonomous_permission(conn, row, actor_id, "contributor")
            approval_id = self.new_id()
            now = self.now_iso()
            expires = self.iso_after(expires_in)
            conn.execute(
                "INSERT INTO autonomous_approvals("
                "id, investigation_id, requested_by, action, risk_level, reason, "
                "status, approver_id, created_at, expires_at, decided_at, decision_comment) "
                "VALUES (?, ?, ?, ?, ?, ?, 'pending', NULL, ?, ?, NULL, '')",
                (approval_id, investigation_id, actor_id, action, risk_level, reason,
                 now, expires),
            )
            self._set_status(conn, investigation_id, "awaiting_approval")
            self._activity(conn, actor_id, "autonomous.approval_requested",
                           project_id=row["project_id"], org_id=row["org_id"],
                           target_type="autonomous_approval", target_id=approval_id,
                           summary="requested approval: " + action)
            return {
                "id": approval_id, "investigation_id": investigation_id,
                "action": action, "risk_level": risk_level, "reason": reason,
                "status": "pending", "created_at": now, "expires_at": expires,
            }

    def list_approvals(self, actor_id: Optional[str],
                       investigation_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._autonomous_row(conn, investigation_id)
            if row is None:
                raise NotFoundError("autonomous investigation not found")
            self._autonomous_permission(conn, row, actor_id, "viewer")
            rows = conn.execute(
                "SELECT * FROM autonomous_approvals WHERE investigation_id = ? ORDER BY created_at DESC",
                (investigation_id,),
            ).fetchall()
            return {"approvals": [self._approval_dict(r) for r in rows]}

    def _approval_dict(self, row: Any) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "investigation_id": row["investigation_id"],
            "requested_by": row["requested_by"],
            "action": row["action"],
            "risk_level": row["risk_level"],
            "reason": row["reason"],
            "status": row["status"],
            "approver_id": row["approver_id"],
            "created_at": row["created_at"],
            "expires_at": row["expires_at"],
            "decided_at": row["decided_at"],
            "decision_comment": row["decision_comment"],
        }

    def approve_action(self, actor_id: Optional[str],
                       approval_id: str, comment: str = "") -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM autonomous_approvals WHERE id = ?", (approval_id,)).fetchone()
            if row is None:
                raise NotFoundError("approval not found")
            inv = self._autonomous_row(conn, row["investigation_id"])
            if inv is None:
                raise NotFoundError("autonomous investigation not found")
            self._autonomous_permission(conn, inv, actor_id, "admin")
            if row["status"] != "pending":
                raise ConflictError("approval has already been decided")
            if row["expires_at"] <= self.now_iso():
                conn.execute("UPDATE autonomous_approvals SET status='expired' WHERE id=?", (approval_id,))
                raise ValidationError("approval has expired")
            # Independent approval: requester may not approve their own
            # approval-required action.
            if row["risk_level"] == "approval_required" and row["requested_by"] == actor_id:
                raise ForbiddenError("self-approval is not permitted for approval-required actions")
            now = self.now_iso()
            conn.execute(
                "UPDATE autonomous_approvals SET status='approved', approver_id=?, "
                "decided_at=?, decision_comment=? WHERE id=?",
                (actor_id, now, clean_text(comment, "comment", max_length=2000, allow_empty=True),
                 approval_id),
            )
            self._set_status(conn, inv["id"], "running")
            self._activity(conn, actor_id, "autonomous.approval_approved",
                           project_id=inv["project_id"], org_id=inv["org_id"],
                           target_type="autonomous_approval", target_id=approval_id,
                           summary="approved action: " + row["action"])
            updated = conn.execute(
                "SELECT * FROM autonomous_approvals WHERE id=?", (approval_id,)).fetchone()
            return self._approval_dict(updated)

    def reject_action(self, actor_id: Optional[str],
                      approval_id: str, comment: str = "") -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM autonomous_approvals WHERE id = ?", (approval_id,)).fetchone()
            if row is None:
                raise NotFoundError("approval not found")
            inv = self._autonomous_row(conn, row["investigation_id"])
            if inv is None:
                raise NotFoundError("autonomous investigation not found")
            self._autonomous_permission(conn, inv, actor_id, "admin")
            if row["status"] != "pending":
                raise ConflictError("approval has already been decided")
            if row["expires_at"] <= self.now_iso():
                conn.execute("UPDATE autonomous_approvals SET status='expired' WHERE id=?", (approval_id,))
                raise ValidationError("approval has expired")
            now = self.now_iso()
            conn.execute(
                "UPDATE autonomous_approvals SET status='rejected', approver_id=?, "
                "decided_at=?, decision_comment=? WHERE id=?",
                (actor_id, now, clean_text(comment, "comment", max_length=2000, allow_empty=True),
                 approval_id),
            )
            self._set_status(conn, inv["id"], "cancelled")
            updated = conn.execute(
                "SELECT * FROM autonomous_approvals WHERE id=?", (approval_id,)).fetchone()
            return self._approval_dict(updated)

    def execute_step(self, actor_id: Optional[str],
                     investigation_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._autonomous_row(conn, investigation_id)
            if row is None:
                raise NotFoundError("autonomous investigation not found")
            self._autonomous_permission(conn, row, actor_id, "contributor")
            config = self._json_load(row["config_json"], {})
            if row["status"] == "draft":
                raise ConflictError("formalize the problem before execution")
            if row["status"] == "paused":
                raise ConflictError("resume the investigation before execution")
            if row["status"] == "awaiting_approval":
                raise ConflictError("resolve pending approval before execution")
            if row["status"] in ("completed", "failed", "cancelled"):
                raise ConflictError("investigation is not executable")
            if row["status"] == "ready":
                self._transition("ready", "running")
                conn.execute(
                    "UPDATE autonomous_investigations SET status='running', started_at=COALESCE(started_at, ?), updated_at=? WHERE id=?",
                    (self.now_iso(), self.now_iso(), investigation_id),
                )
                row = self._autonomous_row(conn, investigation_id)
            if row["steps_executed"] >= row["max_steps"]:
                self._set_status(conn, investigation_id, "completed")
                updated = conn.execute(
                    "SELECT * FROM autonomous_investigations WHERE id=?", (investigation_id,)).fetchone()
                return self._autonomous_dict(conn, updated)
            plan = self._json_load(row["plan_json"], [])
            step = next((s for s in plan if s.get("status") == "pending"), None)
            if step is None:
                self._set_status(conn, investigation_id, "completed")
                updated = conn.execute(
                    "SELECT * FROM autonomous_investigations WHERE id=?", (investigation_id,)).fetchone()
                return self._autonomous_dict(conn, updated)
            risk = self._risk_for_step(step)
            if risk == "prohibited":
                step["status"] = "failed"
                self._persist_plan(conn, investigation_id, plan)
                self._set_status(conn, investigation_id, "failed", "prohibited action requested")
                updated = conn.execute(
                    "SELECT * FROM autonomous_investigations WHERE id=?", (investigation_id,)).fetchone()
                return self._autonomous_dict(conn, updated)
            if risk in ("approval_required",) or (risk == "bounded_experiment" and False):
                # Reserved for future stricter policy; current bounded experiments are auto-run.
                pass
            execution = self._json_load(row["execution_json"], [])
            result_summary: Dict[str, Any] = {}
            experiment_ran = False
            experiment_project_id = config.get("execution_project_id") or row["project_id"]
            # Budget accounting: spent cost from prior execution entries.
            spent = 0.0
            for prior in execution:
                if not isinstance(prior, dict):
                    continue
                pres = prior.get("result")
                if isinstance(pres, dict):
                    c = pres.get("cost", pres.get("estimated_cost"))
                    if c is None and prior.get("step_name") == "run_bounded_experiment" and prior.get("measured"):
                        c = 3.0
                    if c is not None:
                        try:
                            spent += float(c)
                        except (TypeError, ValueError):
                            pass
            estimated_cost = 3.0
            budget_exhausted = False
            if step["name"] == "run_bounded_experiment" and experiment_project_id:
                if spent + estimated_cost > float(row["budget"]) + 1e-9:
                    budget_exhausted = True
                    result_summary = {
                        "rejected": "budget_exhausted",
                        "estimated_cost": estimated_cost,
                        "cost": 0.0,
                        "budget": row["budget"],
                        "spent": spent,
                    }
                    step["status"] = "skipped"
            try:
                if budget_exhausted:
                    pass
                elif step["name"] == "run_bounded_experiment" and experiment_project_id:
                    inv = self.run_investigation(
                        actor_id, experiment_project_id, row["domain"], seed=row["steps_executed"],
                        n_candidates=3, title="Autonomous step %d" % (row["steps_executed"] + 1))
                    experiment_ran = True
                    contradictions = list((inv.get("evidence") or {}).get("contradictions") or [])
                    cost = 3.0
                    exp = (inv.get("result") or {}).get("experiments") if isinstance(inv, dict) else None
                    if isinstance(exp, dict) and "estimated_cost" in exp:
                        try:
                            cost = float(exp["estimated_cost"])
                        except (TypeError, ValueError):
                            pass
                    result_summary = {
                        "investigation_id": inv["id"],
                        "status": inv["status"],
                        "validation_status": inv["validation_status"],
                        "contradictions": contradictions,
                        "cost": cost,
                    }
                    # Update hypotheses conservatively from validation status.
                    hypotheses = self._json_load(row["hypotheses_json"], [])
                    if inv["validation_status"] == "evaluator_validated":
                        if hypotheses:
                            hypotheses[0]["status"] = "supported"
                    elif inv["validation_status"] == "abstained":
                        if len(hypotheses) > 2:
                            hypotheses[2]["status"] = "active"
                    row_hypotheses = hypotheses
                    conn.execute(
                        "UPDATE autonomous_investigations SET hypotheses_json=? WHERE id=?",
                        (json.dumps(row_hypotheses), investigation_id),
                    )
                step["status"] = "completed" if not budget_exhausted else step["status"]
            except Exception as exc:  # noqa: BLE001 - failure must be recorded, not crash
                step["status"] = "failed"
                result_summary = {"error": str(exc)}
                self._set_status(conn, investigation_id, "failed", str(exc))
            execution.append({
                "step_id": step["id"],
                "step_name": step["name"],
                "risk_level": risk,
                "result": result_summary,
                "executed_at": self.now_iso(),
                "measured": experiment_ran,
            })
            now = self.now_iso()
            new_steps_executed = row["steps_executed"] + 1
            conn.execute(
                "UPDATE autonomous_investigations SET plan_json=?, execution_json=?, "
                "steps_executed=?, updated_at=? WHERE id=?",
                (json.dumps(plan), json.dumps(execution), new_steps_executed, now, investigation_id),
            )
            self._activity(conn, actor_id, "autonomous.step_executed",
                           project_id=row["project_id"], org_id=row["org_id"],
                           target_type="autonomous_investigation",
                           target_id=investigation_id,
                           summary="executed step: " + step["name"])
            if self._set_status is not None and False:
                pass
            updated_row = self._autonomous_row(conn, investigation_id)
            # Complete if all steps done or max steps reached.
            if all(s.get("status") in ("completed", "skipped", "failed") for s in plan) \
                    or new_steps_executed >= updated_row["max_steps"]:
                try:
                    self._set_status(conn, investigation_id, "completed")
                except ConflictError:
                    pass
            final_row = conn.execute(
                "SELECT * FROM autonomous_investigations WHERE id=?", (investigation_id,)).fetchone()
            return self._autonomous_dict(conn, final_row)

    def _persist_plan(self, conn: Any, investigation_id: str, plan: List[Dict[str, Any]]) -> None:
        conn.execute(
            "UPDATE autonomous_investigations SET plan_json=?, updated_at=? WHERE id=?",
            (json.dumps(plan), self.now_iso(), investigation_id),
        )

    def build_report(self, actor_id: Optional[str],
                     investigation_id: str) -> Dict[str, Any]:
        with self.db.transaction() as conn:
            row = self._autonomous_row(conn, investigation_id)
            if row is None:
                raise NotFoundError("autonomous investigation not found")
            self._autonomous_permission(conn, row, actor_id, "viewer")
            spec = self._json_load(row["problem_spec_json"], {})
            hypotheses = self._json_load(row["hypotheses_json"], [])
            gaps = self._json_load(row["gaps_json"], [])
            plan = self._json_load(row["plan_json"], [])
            execution = self._json_load(row["execution_json"], [])
            contradictions: List[str] = []
            for entry in execution:
                result = entry.get("result") if isinstance(entry, dict) else None
                if isinstance(result, dict):
                    for item in (result.get("contradictions") or []):
                        text = item if isinstance(item, str) else str(item)
                        if text not in contradictions:
                            contradictions.append(text)
            report = {
                "investigation_id": row["id"],
                "title": row["title"],
                "original_problem": row["problem_statement"],
                "formalized_problem": spec,
                "objectives": spec.get("objectives", []),
                "constraints": spec.get("constraints", []),
                "hypotheses": hypotheses,
                "hypothesis_revisions": [
                    {"id": h["id"], "revision": h.get("revision", 1),
                     "status": h.get("status")}
                    for h in hypotheses
                ],
                "investigation_plan": plan,
                "experiments_proposed": [s for s in plan if s.get("name") == "run_bounded_experiment"],
                "experiments_executed": execution,
                "evidence": execution,
                "contradictions": contradictions,
                "unresolved_questions": [g["description"] for g in gaps],
                "limitations": [
                    "Model outputs are advisory and are not treated as verified evidence.",
                    "Experiments are bounded and may not cover all hypotheses.",
                ],
                "conclusions": [
                    "Investigation status: " + row["status"],
                    "Steps executed: %d of %d" % (row["steps_executed"], row["max_steps"]),
                ],
                "recommendations": [
                    "Continue with the next pending plan step." if any(s.get("status") == "pending" for s in plan)
                    else "No pending steps remain."
                ],
                "decision_history": execution,
                "reproduction": {
                    "domain": row["domain"],
                    "max_steps": row["max_steps"],
                    "budget": row["budget"],
                },
                "provenance": {
                    "created_by": row["created_by"],
                    "created_at": row["created_at"],
                    "updated_at": row["updated_at"],
                },
                "measured_findings": [e for e in execution if e.get("measured")],
                "model_generated_suggestions": [],
                "assumptions": spec.get("assumptions", []),
                "unverified_claims": [g["description"] for g in gaps],
            }
            now = self.now_iso()
            conn.execute(
                "UPDATE autonomous_investigations SET report_json=?, updated_at=? WHERE id=?",
                (json.dumps(report), now, investigation_id),
            )
            updated = conn.execute(
                "SELECT * FROM autonomous_investigations WHERE id=?", (investigation_id,)).fetchone()
            return self._autonomous_dict(conn, updated)

    def model_assist(self, actor_id: Optional[str],
                     investigation_id: str,
                     adapter_name: str = "mock") -> Dict[str, Any]:
        from chaosmind.models.registry import select_adapter
        from chaosmind.models.mock import MockModelAdapter
        from chaosmind.models.assist import ModelAssistant
        from chaosmind.core.problem import ProblemSpec, Variable, Objective

        with self.db.transaction() as conn:
            row = self._autonomous_row(conn, investigation_id)
            if row is None:
                raise NotFoundError("autonomous investigation not found")
            self._autonomous_permission(conn, row, actor_id, "contributor")
            adapter = select_adapter(adapter_name)
            if adapter is None or not adapter.is_available():
                result = {"status": "skipped", "reason": "model adapter unavailable",
                          "ai_generated": True, "authority": "advisory"}
                conn.execute(
                    "UPDATE autonomous_investigations SET updated_at=? WHERE id=?",
                    (self.now_iso(), investigation_id),
                )
                return {"investigation_id": investigation_id, "model_assistance": result}
            spec = self._json_load(row["problem_spec_json"], {})
            problem = ProblemSpec(
                name=row["title"],
                description=row["problem_statement"],
                variables=[],
                objectives=[Objective(name=o) for o in spec.get("objectives", [])] or [Objective(name="objective")],
            )
            assistant = ModelAssistant(adapter)
            pre = assistant.pre_solution(problem, None, [])
            assistance = {
                "status": "completed",
                "ai_generated": True,
                "authority": "advisory",
                "verified_by_domain": False,
                "provider": getattr(adapter, "name", adapter_name),
                "real_inference": not isinstance(adapter, MockModelAdapter),
                "result": pre,
            }
            execution = self._json_load(row["execution_json"], [])
            execution.append({
                "step_name": "model_assistance",
                "risk_level": "safe_analysis",
                "result": assistance,
                "executed_at": self.now_iso(),
                "measured": False,
            })
            conn.execute(
                "UPDATE autonomous_investigations SET execution_json=?, updated_at=? WHERE id=?",
                (json.dumps(execution), self.now_iso(), investigation_id),
            )
            self._activity(conn, actor_id, "autonomous.model_assisted",
                           project_id=row["project_id"], org_id=row["org_id"],
                           target_type="autonomous_investigation",
                           target_id=investigation_id,
                           summary="ran advisory model assistance")
            return {"investigation_id": investigation_id, "model_assistance": assistance}
