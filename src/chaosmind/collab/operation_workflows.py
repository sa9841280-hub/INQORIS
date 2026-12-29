"""Small cross-operation workflow engine.

A workflow has a name and ordered steps. Each step has a name, an operation
name, optional dependencies and a request builder. Step outputs are stored in
``workflow_execution_steps`` and a dependent step receives them by step name.

The registered workflow is also an operation (``workflow.code.review``), so it
uses the existing execution lifecycle and needs no new run route.
"""
from __future__ import annotations

import json
import os
import time
from typing import Any, Callable, Dict, List, Optional

from .errors import NotFoundError
from .operations import Operation, get as get_operation, register
from .security import redact_data, redact_text

STEPS_TABLE = "workflow_execution_steps"
PLACEHOLDER_REVIEW = {
    "summary": {},
    "findings": [],
}


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


class WorkflowStep:
    """One named step in a workflow."""

    def __init__(self, name: str, operation: str,
                 depends_on: Optional[List[str]],
                 build_request: Callable[[Dict[str, Any], Dict[str, Any]], Dict[str, Any]]):
        self.name = name
        self.operation = operation
        self.depends_on = list(depends_on or [])
        self.build_request = build_request


class Workflow(Operation):
    """Base workflow contract. A workflow is also an operation."""

    name: str = ""
    steps: List[WorkflowStep] = []

    def preview_outputs(self, request: Dict[str, Any]) -> Dict[str, Any]:
        return {}

    def validate(self, request: Any) -> List[str]:
        raise NotImplementedError

    def run(self, context: Dict[str, Any], request: Dict[str, Any]) -> Dict[str, Any]:
        raise NotImplementedError


_WORKFLOWS: Dict[str, Workflow] = {}


def register_workflow(workflow: Workflow) -> Workflow:
    if not isinstance(workflow, Workflow) or not workflow.name:
        raise ValueError("workflow must have a non-empty name")
    _WORKFLOWS[workflow.name] = workflow
    register(workflow)
    return workflow


def get_workflow(name: str) -> Workflow:
    if name not in _WORKFLOWS:
        known = ", ".join(workflow_names()) or "(none)"
        raise LookupError(
            "unknown workflow %r; known workflows: %s" % (name, known))
    return _WORKFLOWS[name]


def workflow_names() -> List[str]:
    return sorted(_WORKFLOWS.keys())


def _load_step_rows(db: Any, execution_id: str) -> Dict[str, Any]:
    with db.transaction() as conn:
        rows = conn.execute(
            "SELECT * FROM %s WHERE execution_id = ? ORDER BY rowid ASC" % STEPS_TABLE,
            (execution_id,),
        ).fetchall()
    return {row["step_name"]: row for row in rows}


def _write_step_row(db: Any, execution_id: str, step: WorkflowStep, *,
                    status: str, attempt: int, input_json: str,
                    output_json: Optional[str], error: Optional[str],
                    started_at: Optional[str], finished_at: Optional[str]) -> None:
    if isinstance(error, str):
        error = redact_text(error)
    with db.immediate_transaction() as conn:
        conn.execute(
            "INSERT INTO %s (execution_id, step_name, operation, status, attempt, "
            "input_json, output_json, error, started_at, finished_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(execution_id, step_name) DO UPDATE SET "
            "operation=excluded.operation, status=excluded.status, "
            "attempt=excluded.attempt, input_json=excluded.input_json, "
            "output_json=excluded.output_json, error=excluded.error, "
            "started_at=excluded.started_at, finished_at=excluded.finished_at"
            % STEPS_TABLE,
            (execution_id, step.name, step.operation, status, attempt,
             input_json, output_json, error, started_at, finished_at),
        )
        conn.commit()


def _step_request_json(value: Any) -> str:
    return json.dumps(redact_data(value), sort_keys=True, default=str)


class WorkflowRunError(RuntimeError):
    """A readable failure that names the failed workflow step."""


class CodeReviewWorkflow(Workflow):
    name = "workflow.code.review"
    allowed_keys = frozenset({"root", "out_dir", "files", "max_findings", "title"})
    steps = [
        WorkflowStep(
            "review", "code.review.static", [],
            lambda request, outputs: {
                key: request[key]
                for key in ("root", "files", "max_findings")
                if key in request
            },
        ),
        WorkflowStep(
            "report", "code.review.report", ["review"],
            lambda request, outputs: {
                key: value for key, value in (
                    ("review", outputs.get("review") or PLACEHOLDER_REVIEW),
                    ("out_dir", request.get("out_dir")),
                    ("title", request.get("title") if "title" in request else None),
                ) if value is not None or key == "out_dir"
            },
        ),
    ]

    def preview_outputs(self, request: Dict[str, Any]) -> Dict[str, Any]:
        return {"review": PLACEHOLDER_REVIEW}

    def validate(self, request: Any) -> List[str]:
        if not isinstance(request, dict):
            return ["request must be an object"]
        errors: List[str] = []
        for key in sorted(request.keys()):
            if key not in self.allowed_keys:
                errors.append("unknown request key: %s" % key)

        root = request.get("root")
        if "root" not in request or root is None or (
                isinstance(root, str) and not root.strip()):
            errors.append("root is required")
        elif not isinstance(root, str):
            errors.append("root must be a string")
        elif not os.path.isabs(root):
            errors.append("root must be an absolute path")
        else:
            from .operations_code_review import _within_allowed_base
            if not _within_allowed_base(root):
                errors.append("root is outside the allowed analysis roots")

        out_dir = request.get("out_dir")
        if "out_dir" not in request or out_dir is None or (
                isinstance(out_dir, str) and not out_dir.strip()):
            errors.append("out_dir is required")
        elif not isinstance(out_dir, str):
            errors.append("out_dir must be a string")
        elif not os.path.isabs(out_dir):
            errors.append("out_dir must be an absolute path")
        else:
            from .operations_code_review import _within_allowed_base
            if not _within_allowed_base(out_dir):
                errors.append("out_dir is outside the allowed analysis roots")

        if "title" in request and not isinstance(request["title"], str):
            errors.append("title must be a string")

        # Validate review-only fields through the real step operation. A path
        # that does not exist is a step-run failure, so remove only that error.
        root_ok = (isinstance(root, str) and os.path.isabs(root)
                   and not any("root" in error for error in errors))
        if root_ok:
            review_request = {
                key: request[key]
                for key in ("root", "files", "max_findings")
                if key in request
            }
            try:
                review_errors = get_operation("code.review.static").validate(
                    review_request)
            except Exception as exc:
                review_errors = ["could not validate review step: %s" % exc]
            for error in review_errors:
                if error == "root must be an existing directory":
                    continue
                errors.append(error)
        return errors

    def run(self, context: Dict[str, Any], request: Dict[str, Any]) -> Dict[str, Any]:
        errors = self.validate(request)
        if errors:
            raise ValueError("; ".join(errors))
        db = context.get("db")
        execution_id = context.get("execution_id")
        if db is None or not execution_id:
            raise ValueError("workflow requires a database and an execution id")
        rows = _load_step_rows(db, execution_id)

        preview_outputs = self.preview_outputs(request)
        step_requests: Dict[str, Any] = {}
        step_errors: Dict[str, List[str]] = {}
        for step in self.steps:
            try:
                step_request = step.build_request(request, preview_outputs)
            except Exception as exc:
                step_errors[step.name] = [
                    "could not build step request: %s" % exc]
                continue
            step_requests[step.name] = step_request
            step_errors[step.name] = get_operation(step.operation).validate(
                step_request)

        failed_name = next(
            (step.name for step in self.steps if step_errors.get(step.name)),
            None)
        if failed_name is not None:
            self._record_failure_rows(db, execution_id, request, rows,
                                      step_requests, step_errors, failed_name)
            messages = step_errors[failed_name]
            raise WorkflowRunError(
                "workflow step '%s' failed: %s"
                % (failed_name, "; ".join(messages)))

        outputs: Dict[str, Any] = {}
        final_rows: List[Dict[str, Any]] = []
        for index, step in enumerate(self.steps):
            existing = rows.get(step.name)
            if existing is not None and existing["status"] == "succeeded":
                try:
                    outputs[step.name] = json.loads(existing["output_json"] or "{}")
                except Exception as exc:
                    raise WorkflowRunError(
                        "workflow step '%s' stored output is not valid JSON: %s"
                        % (step.name, exc)) from exc
                final_rows.append({
                    "step_name": step.name, "operation": step.operation,
                    "status": "succeeded", "attempt": existing["attempt"],
                })
                continue

            attempt = int(existing["attempt"] if existing is not None else 0) + 1
            started_at = _now_iso()
            step_request: Dict[str, Any] = {}
            validation_errors: List[str] = []
            try:
                step_request = step.build_request(request, outputs)
                validation_errors = get_operation(step.operation).validate(
                    step_request)
                if validation_errors:
                    raise ValueError("; ".join(validation_errors))
                output = get_operation(step.operation).run(context, step_request)
                if not isinstance(output, dict):
                    raise ValueError("step returned a non-object result")
            except (KeyboardInterrupt, SystemExit):
                raise
            except Exception as exc:
                message = "; ".join(validation_errors) if validation_errors else str(exc)
                _write_step_row(
                    db, execution_id, step, status="failed", attempt=attempt,
                    input_json=_step_request_json(step_request), output_json=None,
                    error=message, started_at=started_at, finished_at=_now_iso())
                self._skip_after(db, execution_id, rows, index, step.name, message)
                raise WorkflowRunError(
                    "workflow step '%s' failed: %s" % (step.name, message)) from exc

            finished_at = _now_iso()
            _write_step_row(
                db, execution_id, step, status="succeeded", attempt=attempt,
                input_json=_step_request_json(step_request),
                output_json=json.dumps(redact_data(output), sort_keys=True, default=str),
                error=None, started_at=started_at, finished_at=finished_at)
            outputs[step.name] = output
            final_rows.append({
                "step_name": step.name, "operation": step.operation,
                "status": "succeeded", "attempt": attempt,
            })

        report_output = outputs.get("report") or {}
        return {
            "workflow": self.name,
            "status": "succeeded",
            "steps": final_rows,
            "report_path": report_output.get("report_path"),
            "report_sha256": report_output.get("sha256"),
            "summary": report_output.get("summary"),
            "findings": report_output.get("findings"),
            "generated_at": report_output.get("generated_at"),
        }

    def _record_failure_rows(self, db: Any, execution_id: str,
                             request: Dict[str, Any], rows: Dict[str, Any],
                             step_requests: Dict[str, Any],
                             step_errors: Dict[str, List[str]],
                             failed_name: str) -> None:
        for step in self.steps:
            existing = rows.get(step.name)
            if existing is not None and existing["status"] == "succeeded":
                continue
            step_request = step_requests.get(step.name, {})
            if step.name == failed_name:
                attempt = int(existing["attempt"] if existing is not None else 0) + 1
                _write_step_row(
                    db, execution_id, step, status="failed", attempt=attempt,
                    input_json=_step_request_json(step_request), output_json=None,
                    error="; ".join(step_errors.get(step.name) or []),
                    started_at=_now_iso(), finished_at=_now_iso())
            else:
                _write_step_row(
                    db, execution_id, step, status="skipped",
                    attempt=int(existing["attempt"] if existing is not None else 0),
                    input_json=_step_request_json(step_request), output_json=None,
                    error="workflow step '%s' failed" % failed_name,
                    started_at=None, finished_at=_now_iso())

    def _skip_after(self, db: Any, execution_id: str,
                    rows: Dict[str, Any], failed_index: int,
                    failed_name: str, message: str) -> None:
        for step in self.steps[failed_index + 1:]:
            existing = rows.get(step.name)
            _write_step_row(
                db, execution_id, step, status="skipped",
                attempt=int(existing["attempt"] if existing is not None else 0),
                input_json="{}", output_json=None,
                error="workflow step '%s' failed: %s" % (failed_name, message),
                started_at=None, finished_at=_now_iso())


register_workflow(CodeReviewWorkflow())


def list_execution_steps(db: Any, execution_id: str) -> List[Dict[str, Any]]:
    """Return ordered step rows without the input and output bodies."""
    with db.transaction() as conn:
        exists = conn.execute(
            "SELECT id FROM workflow_executions WHERE id = ?",
            (execution_id,)).fetchone()
        if exists is None:
            raise NotFoundError("execution %s not found" % execution_id)
        rows = conn.execute(
            "SELECT * FROM %s WHERE execution_id = ? ORDER BY rowid ASC"
            % STEPS_TABLE,
            (execution_id,),
        ).fetchall()
    return [{
        "step_name": row["step_name"],
        "operation": row["operation"],
        "status": row["status"],
        "attempt": row["attempt"],
        "error": row["error"],
        "started_at": row["started_at"],
        "finished_at": row["finished_at"],
    } for row in rows]


class ProjectDiagnosticsWorkflow(Workflow):
    name = "workflow.project.diagnostics"
    allowed_keys = frozenset({"root", "out_dir", "files", "max_findings", "log_file", "title"})
    steps = [
        WorkflowStep(
            "summary", "project.structure.summary", [],
            lambda request, outputs: {
                key: request[key]
                for key in ("root", "files", "log_file")
                if key in request
            },
        ),
        WorkflowStep(
            "diagnostics", "project.diagnostics", ["summary"],
            lambda request, outputs: {
                key: value for key, value in (
                    ("root", request.get("root")),
                    ("files", request.get("files")),
                    ("max_findings", request.get("max_findings")),
                    ("log_file", request.get("log_file")),
                ) if value is not None or key in ("root",)
            },
        ),
        WorkflowStep(
            "report", "project.diagnostics.report", ["diagnostics"],
            lambda request, outputs: {
                key: value for key, value in (
                    ("diagnostics", outputs.get("diagnostics") or {"summary": {}, "findings": []}),
                    ("out_dir", request.get("out_dir")),
                    ("title", request.get("title") if "title" in request else None),
                ) if value is not None or key == "out_dir"
            },
        ),
    ]

    def preview_outputs(self, request):
        return {"diagnostics": {"summary": {}, "findings": []}}

    def validate(self, request):
        if not isinstance(request, dict):
            return ["request must be an object"]
        errors = []
        for key in sorted(request.keys()):
            if key not in self.allowed_keys:
                errors.append("unknown request key: %s" % key)
        root = request.get("root")
        if "root" not in request or root is None or (isinstance(root, str) and not root.strip()):
            errors.append("root is required")
        elif not isinstance(root, str):
            errors.append("root must be a string")
        elif not os.path.isabs(root):
            errors.append("root must be an absolute path")
        else:
            from .operations_code_review import _within_allowed_base
            if not _within_allowed_base(root):
                errors.append("root is outside the allowed analysis roots")
        out_dir = request.get("out_dir")
        if "out_dir" not in request or out_dir is None or (isinstance(out_dir, str) and not out_dir.strip()):
            errors.append("out_dir is required")
        elif not isinstance(out_dir, str):
            errors.append("out_dir must be a string")
        elif not os.path.isabs(out_dir):
            errors.append("out_dir must be an absolute path")
        else:
            from .operations_code_review import _within_allowed_base
            if not _within_allowed_base(out_dir):
                errors.append("out_dir is outside the allowed analysis roots")
        if "title" in request and not isinstance(request["title"], str):
            errors.append("title must be a string")
        return errors

    def run(self, context, request):
        errors = self.validate(request)
        if errors:
            raise ValueError("; ".join(errors))
        db = context.get("db")
        execution_id = context.get("execution_id")
        if db is None or not execution_id:
            raise ValueError("workflow requires a database and an execution id")
        # delegate to base Workflow.run by temporarily acting as CodeReviewWorkflow-like
        rows = _load_step_rows(db, execution_id)
        preview_outputs = self.preview_outputs(request)
        step_requests = {}
        step_errors = {}
        for step in self.steps:
            try:
                step_request = step.build_request(request, preview_outputs)
            except Exception as exc:
                step_errors[step.name] = ["could not build step request: %s" % exc]
                continue
            step_requests[step.name] = step_request
            step_errors[step.name] = get_operation(step.operation).validate(step_request)
        failed_name = next((step.name for step in self.steps if step_errors.get(step.name)), None)
        if failed_name is not None:
            self._record_failure_rows(db, execution_id, request, rows, step_requests, step_errors, failed_name)
            messages = step_errors[failed_name]
            raise WorkflowRunError("workflow step '%s' failed: %s" % (failed_name, "; ".join(messages)))
        outputs = {}
        final_rows = []
        for index, step in enumerate(self.steps):
            existing = rows.get(step.name)
            if existing is not None and existing["status"] == "succeeded":
                try:
                    outputs[step.name] = json.loads(existing["output_json"] or "{}")
                except Exception as exc:
                    raise WorkflowRunError("workflow step '%s' stored output is not valid JSON: %s" % (step.name, exc)) from exc
                final_rows.append({"step_name": step.name, "operation": step.operation, "status": "succeeded", "attempt": existing["attempt"]})
                continue
            attempt = int(existing["attempt"] if existing is not None else 0) + 1
            started_at = _now_iso()
            step_request = {}
            validation_errors = []
            try:
                step_request = step.build_request(request, outputs)
                validation_errors = get_operation(step.operation).validate(step_request)
                if validation_errors:
                    raise ValueError("; ".join(validation_errors))
                output = get_operation(step.operation).run(context, step_request)
                if not isinstance(output, dict):
                    raise ValueError("step returned a non-object result")
            except (KeyboardInterrupt, SystemExit):
                raise
            except Exception as exc:
                message = "; ".join(validation_errors) if validation_errors else str(exc)
                _write_step_row(db, execution_id, step, status="failed", attempt=attempt, input_json=_step_request_json(step_request), output_json=None, error=message, started_at=started_at, finished_at=_now_iso())
                self._skip_after(db, execution_id, rows, index, step.name, message)
                raise WorkflowRunError("workflow step '%s' failed: %s" % (step.name, message)) from exc
            finished_at = _now_iso()
            _write_step_row(db, execution_id, step, status="succeeded", attempt=attempt, input_json=_step_request_json(step_request), output_json=json.dumps(redact_data(output), sort_keys=True, default=str), error=None, started_at=started_at, finished_at=finished_at)
            outputs[step.name] = output
            final_rows.append({"step_name": step.name, "operation": step.operation, "status": "succeeded", "attempt": attempt})
        report_output = outputs.get("report") or {}
        return {
            "workflow": self.name,
            "status": "succeeded",
            "steps": final_rows,
            "report_path": report_output.get("report_path"),
            "report_sha256": report_output.get("sha256"),
            "summary": report_output.get("summary"),
            "findings": report_output.get("findings"),
            "generated_at": report_output.get("generated_at"),
        }


register_workflow(ProjectDiagnosticsWorkflow())
