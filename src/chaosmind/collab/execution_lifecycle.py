"""Workflow execution lifecycle: create, claim, run, retry, recover."""
from __future__ import annotations

import json
import os
import re
import sqlite3
import time
import uuid
from typing import Any, Optional, Callable, Dict, List

from .db import Database
from .workflow_execution import start_execution, complete_execution
from .failure_codes import resolve_code, FailureCode, PLATFORM_TO_FAILURE
from .errors import ForbiddenError, NotFoundError, ConflictError, PlatformError, ValidationError
from .plans import get_plan
from .security import redact_data, redact_text
from .operations import get as get_operation, names as operation_names
from .desktop_session import (
    validate_desktop_session, desktop_session_token as _desktop_session_token_value,
)



def local_unlimited_operations_enabled() -> bool:
    raw = os.environ.get("CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS", "")
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _is_local_client(client_ip: Any) -> bool:
    if not isinstance(client_ip, str):
        return False
    value = client_ip.strip().lower()
    return value in ("127.0.0.1", "::1", "localhost", "::ffff:127.0.0.1")

_PROJECT_ID_SHAPE_RE = re.compile(r"^[0-9a-f]{32}$")
_PROJECT_SLUG_SHAPE_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def _desktop_session_candidates(desktop_session=None, desktop_session_token=None,
                                 desktop_session_id=None) -> list:
    candidates = []
    for value in (desktop_session, desktop_session_token, desktop_session_id):
        if value is None:
            continue
        if isinstance(value, (list, tuple)):
            candidates.extend(value)
        elif isinstance(value, dict):
            candidates.append(value)
        else:
            candidates.append(value)
    # Also unwrap common bundle shapes.
    normalized = []
    for value in candidates:
        if isinstance(value, dict):
            for key in ("token", "session_token", "desktop_session",
                        "desktop_session_token", "id", "session_id"):
                item = value.get(key)
                if item is not None:
                    normalized.append(item)
        else:
            normalized.append(value)
    return normalized


def _valid_project_reference_shape(project_reference: Any) -> bool:
    if not isinstance(project_reference, str):
        return False
    if _PROJECT_ID_SHAPE_RE.match(project_reference):
        return True
    return (len(project_reference) <= 60
            and bool(_PROJECT_SLUG_SHAPE_RE.match(project_reference)))


def _resolve_project_id(db: Database, project_reference: str) -> str:
    if not _valid_project_reference_shape(project_reference):
        raise ValidationError("project reference must be a project id or slug")
    with db.transaction() as conn:
        project = conn.execute(
            "SELECT id FROM projects WHERE id = ? OR slug = ? COLLATE NOCASE",
            (project_reference, project_reference),
        ).fetchone()
    if project is None:
        raise NotFoundError("project %s not found" % project_reference)
    return project["id"]


def _resolve_operation_name(operation: Any) -> str:
    if not isinstance(operation, str) or not operation:
        known = ", ".join(operation_names()) or "(none)"
        raise ValidationError("unknown operation %r; known operations: %s" % (operation, known))
    try:
        return get_operation(operation).name
    except LookupError as exc:
        raise ValidationError(str(exc)) from exc


def _require_project_contributor(db: Database, project_reference: str, actor_id: str) -> str:
    if not _valid_project_reference_shape(project_reference):
        raise ValidationError("project reference must be a project id or slug")
    with db.transaction() as conn:
        user = conn.execute("SELECT * FROM users WHERE id = ?", (actor_id,)).fetchone()
        if user is None:
            user = conn.execute("SELECT * FROM users WHERE username = ? COLLATE NOCASE", (actor_id,)).fetchone()
        if user is None:
            raise ForbiddenError("authentication is required")
        project = conn.execute("SELECT * FROM projects WHERE id = ? OR slug = ? COLLATE NOCASE", (project_reference, project_reference)).fetchone()
        if project is None:
            raise NotFoundError("project %s not found" % project_reference)
        if project["owner_id"] == user["id"]:
            return project["id"]
        member_role = conn.execute("SELECT role FROM project_members WHERE project_id = ? AND user_id = ?", (project["id"], user["id"])).fetchone()
        if member_role is None:
            raise ForbiddenError("insufficient project permission")
        role = member_role["role"]
        if role not in ("contributor", "admin", "owner"):
            raise ForbiddenError("insufficient project permission")
        return project["id"]


def _ensure_table(conn) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS workflow_executions (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            workflow_id TEXT,
            actor_id TEXT NOT NULL,
            domain TEXT,
            operation TEXT NOT NULL DEFAULT 'workflow.execution',
            status TEXT NOT NULL CHECK (status IN ('queued','running','succeeded','failed','unknown','cancelled')),
            failure_code TEXT,
            attempt_count INTEGER NOT NULL DEFAULT 0,
            max_attempts INTEGER NOT NULL DEFAULT 3,
            idempotency_key TEXT,
            request_json TEXT NOT NULL DEFAULT '{}',
            result_json TEXT,
            error_json TEXT,
            progress_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            started_at TEXT,
            heartbeat_at TEXT,
            finished_at TEXT,
            UNIQUE (project_id, idempotency_key)
        )""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_workflow_executions_project_status ON workflow_executions(project_id, status)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_workflow_executions_workflow_id ON workflow_executions(workflow_id)")

def _validate_execution_request(request: Any) -> None:
    if not isinstance(request, dict):
        raise ValidationError("request must be a JSON object")
    if "parts" in request and request["parts"] is not None:
        parts = request["parts"]
        if not isinstance(parts, list):
            raise ValidationError("parts must be a list of objects")
        for item in parts:
            if not isinstance(item, dict):
                raise ValidationError("parts entries must be objects with an id")
    if "seed" in request and request["seed"] is not None:
        if isinstance(request["seed"], bool) or not isinstance(request["seed"], int):
            raise ValidationError("seed must be an integer")
    if "n_candidates" in request and request["n_candidates"] is not None:
        if isinstance(request["n_candidates"], bool) or not isinstance(request["n_candidates"], int):
            raise ValidationError("n_candidates must be an integer")
    if "budget" in request and request["budget"] is not None:
        if isinstance(request["budget"], bool) or not isinstance(request["budget"], (int, float)):
            raise ValidationError("budget must be a number")
    if "tolerance" in request and request["tolerance"] is not None:
        if isinstance(request["tolerance"], bool) or not isinstance(request["tolerance"], (int, float, list, dict)):
            raise ValidationError("tolerance must be a number, list or object")
    if "strategy" in request and request["strategy"] is not None:
        if not isinstance(request["strategy"], str):
            raise ValidationError("strategy must be a string")


def _save_problem_workflow_row(db: Database, execution_id: str, result: dict) -> None:
    with db.immediate_transaction() as conn:
        _ensure_table(conn)
        row = conn.execute("SELECT * FROM workflow_executions WHERE id = ?", (execution_id,)).fetchone()
        if row is None:
            return
        if row["status"] not in ("queued", "running"):
            return
        project = conn.execute(
            "SELECT id FROM projects WHERE id = ? OR slug = ? COLLATE NOCASE",
            (row["project_id"], row["project_id"]),
        ).fetchone()
        if project is None:
            return
        workflow_id = result.get("workflow_id") or str(uuid.uuid4())
        result["workflow_id"] = workflow_id
        validation = result.get("validation")
        if not isinstance(validation, dict) or "status" not in validation:
            validation = {"status": "unknown", "reasons": []}
        validation_status = validation.get("status")
        if validation_status is None:
            validation_status = "unknown"
        try:
            request = json.loads(row["request_json"]) if row["request_json"] else {}
        except Exception:
            request = {}
        now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        conn.execute(
            "INSERT OR IGNORE INTO problem_workflows(id, project_id, actor_id, domain, problem_name, status, validation_status, config_json, decomposition_json, stages_json, validation_json, reusable_json, result_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                workflow_id,
                project["id"],
                row["actor_id"],
                row["domain"],
                result.get("problem_name") or "",
                "completed",
                str(validation_status),
                json.dumps({"execution_id": row["id"], "request": request}, sort_keys=True, default=str),
                json.dumps(result.get("decomposition") or {}, sort_keys=True, default=str),
                json.dumps(result.get("stages") or [], sort_keys=True, default=str),
                json.dumps(validation, sort_keys=True, default=str),
                json.dumps(result.get("reusable_result") or {}, sort_keys=True, default=str),
                json.dumps(result, sort_keys=True, default=str),
                now_iso,
                now_iso,
            ),
        )
        conn.commit()


MAX_EXECUTION_DEPTH = 8


def _check_parent(conn, project_id: str, parent_execution_id: str) -> None:
    """Refuse a parent that is missing, in another project, cyclic or too deep.

    The walk goes up the parent chain. The chain may hold at most
    ``MAX_EXECUTION_DEPTH - 1`` ancestors, so the new row sits at depth 8 or
    less.
    """
    if not isinstance(parent_execution_id, str) or not parent_execution_id:
        raise ValidationError("parent_execution_id must be a non-empty string")
    seen = set()
    current = parent_execution_id
    found = 0
    ancestors = 0
    while current:
        if current in seen:
            raise ValidationError("parent execution chain contains a cycle")
        seen.add(current)
        row = conn.execute(
            "SELECT id, project_id, parent_execution_id FROM workflow_executions WHERE id = ?",
            (current,)).fetchone()
        if row is None:
            if found == 0:
                raise NotFoundError("parent execution not found")
            raise ValidationError("parent execution chain is broken")
        if found == 0 and row["project_id"] != project_id:
            raise ValidationError("parent execution belongs to a different project")
        found += 1
        ancestors += 1
        if ancestors > MAX_EXECUTION_DEPTH - 1:
            raise ValidationError(
                "execution depth limit of %d exceeded" % MAX_EXECUTION_DEPTH)
        current = dict(row).get("parent_execution_id")


def _create_execution_impl(
    db: Database,
    *,
    project_reference: str,
    actor_id: str,
    domain: str,
    request: dict,
    idempotency_key: str,
    max_attempts: int = 3,
    operation: str = "workflow.execution",
    parent_execution_id: Any = None,
    client_ip: Any = None,
    desktop_session: Any = None,
    desktop_session_token: Any = None,
    desktop_session_id: Any = None,
) -> dict:
    project_id = _require_project_contributor(db, project_reference, actor_id)
    _validate_execution_request(request)
    operation_name = _resolve_operation_name(operation)
    if parent_execution_id is not None:
        with db.transaction() as conn:
            _ensure_table(conn)
            _check_parent(conn, project_id, parent_execution_id)
    try:
        status, exec_id = start_execution(
            db, scope_id=project_id, execution_type="wf", idempotency_key=idempotency_key, request_data=request
        )
    except ConflictError as exc:
        raise ConflictError("idempotency key reused with different request") from exc

    now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    safe_request_json = json.dumps(redact_data(request), sort_keys=True)
    with db.immediate_transaction() as conn:
        _ensure_table(conn)
        row = conn.execute(
            "SELECT * FROM workflow_executions WHERE project_id = ? AND idempotency_key = ?",
            (project_id, idempotency_key),
        ).fetchone()
        if row is not None:
            return {
                "_replay": True,
                "id": row["id"],
                "project_id": row["project_id"],
                "workflow_id": row["workflow_id"],
                "actor_id": row["actor_id"],
                "domain": row["domain"],
                "operation": row["operation"],
                "status": row["status"],
                "failure_code": row["failure_code"],
                "attempt_count": row["attempt_count"],
                "max_attempts": row["max_attempts"],
                "idempotency_key": row["idempotency_key"],
                "request_json": row["request_json"],
                "result_json": row["result_json"],
                "error_json": row["error_json"],
                "progress_json": row["progress_json"],
                "parent_execution_id": dict(row).get("parent_execution_id"),
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
                "started_at": row["started_at"],
                "heartbeat_at": row["heartbeat_at"],
                "finished_at": row["finished_at"],
            }
        # Enforce the plan's monthly operation limit for this tenancy scope.
        try:
            project_row = conn.execute(
                "SELECT org_id, owner_id FROM projects WHERE id = ?", (project_id,)).fetchone()
        except Exception:
            project_row = None
        org_id = project_row["org_id"] if project_row is not None else None
        month_start = now_iso[:7] + "-01T00:00:00Z"
        if org_id is not None:
            used_row = conn.execute(
                "SELECT COUNT(*) FROM workflow_executions we "
                "JOIN projects p ON p.id = we.project_id "
                "WHERE p.org_id = ? AND we.created_at >= ? "
                "AND (we.progress_json IS NULL OR we.progress_json NOT LIKE ?)",
                (org_id, month_start, "%quota_exempt%"),
            ).fetchone()
        else:
            used_row = conn.execute(
                "SELECT COUNT(*) FROM workflow_executions we "
                "JOIN projects p ON p.id = we.project_id "
                "WHERE p.org_id IS NULL AND p.owner_id = ? AND we.created_at >= ? "
                "AND (we.progress_json IS NULL OR we.progress_json NOT LIKE ?)",
                (actor_id, month_start, "%quota_exempt%"),
            ).fetchone()
        used = int(used_row[0]) if used_row is not None else 0
        plan = None
        try:
            plan = get_plan(db)
        except Exception:
            plan = None
        limit = None
        if isinstance(plan, dict):
            limit = (plan.get("limits") or {}).get("max_operations_per_month")
            if limit is None:
                limit = (plan.get("limits") or {}).get("operations_per_month")
        if limit is not None and used >= int(limit):
            raise ValidationError(
                "operation limit reached for this plan (%d per month); "
                "current usage %d; raise it with inqoris plan set "
                "--max-operations-per-month N" % (int(limit), used))
        desktop_candidates = _desktop_session_candidates(
            desktop_session, desktop_session_token, desktop_session_id)
        desktop_valid = any(
            validate_desktop_session(candidate) for candidate in desktop_candidates
        ) if desktop_candidates else False
        if not desktop_candidates:
            desktop_valid = False
        quota_exempt = bool(
            local_unlimited_operations_enabled()
            and _is_local_client(client_ip)
            and desktop_valid
        )
        progress_json = "{\"quota_exempt\": true}" if quota_exempt else "{}"
        real_id = str(uuid.uuid4())
        conn.execute(
            "INSERT INTO workflow_executions (id, project_id, workflow_id, actor_id, domain, operation, status, failure_code, attempt_count, max_attempts, idempotency_key, request_json, result_json, error_json, progress_json, parent_execution_id, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (real_id, project_id, None, actor_id, domain, operation_name, "queued", None, 0, max_attempts, idempotency_key, safe_request_json, None, None, progress_json, parent_execution_id, now_iso, now_iso),
        )
        conn.commit()
    # Store the execution id in the idempotency key for replay
    complete_execution(db, scope_id=project_id, execution_type="wf", idempotency_key=idempotency_key, response={"execution_id": real_id, "attempts": 0, "retry_records": []})
    return {
        "_replay": False,
        "id": real_id,
        "project_id": project_id,
        "workflow_id": None,
        "actor_id": actor_id,
        "domain": domain,
        "operation": operation_name,
        "status": "queued",
        "failure_code": None,
        "attempt_count": 0,
        "max_attempts": max_attempts,
        "idempotency_key": idempotency_key,
        "request_json": safe_request_json,
        "result_json": None,
        "error_json": None,
        "progress_json": "{}",
        "parent_execution_id": parent_execution_id,
        "created_at": now_iso,
        "updated_at": now_iso,
        "started_at": None,
        "heartbeat_at": None,
        "finished_at": None,
    }


def _constraint_error(exc: sqlite3.IntegrityError, project_reference: str):
    detail = str(exc).lower()
    if "foreign key" in detail:
        return NotFoundError("project %s not found" % project_reference)
    if "unique" in detail or "primary key" in detail:
        return ConflictError("execution request conflicts with an existing execution")
    return ValidationError("execution request violates a database constraint")


def create_execution(
    db: Database,
    *,
    project_reference: str,
    actor_id: str,
    domain: str,
    request: dict,
    idempotency_key: str,
    max_attempts: int = 3,
    operation: str = "workflow.execution",
    parent_execution_id: Any = None,
    client_ip: Any = None,
    desktop_session: Any = None,
    desktop_session_token: Any = None,
    desktop_session_id: Any = None,
) -> dict:
    try:
        return _create_execution_impl(
            db, project_reference=project_reference, actor_id=actor_id,
            domain=domain, request=request, idempotency_key=idempotency_key,
            max_attempts=max_attempts, operation=operation,
            parent_execution_id=parent_execution_id,
            client_ip=client_ip,
            desktop_session=desktop_session,
            desktop_session_token=desktop_session_token,
            desktop_session_id=desktop_session_id)
    except sqlite3.IntegrityError as exc:
        raise _constraint_error(exc, project_reference) from exc


def claim_execution(db, execution_id):
    now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with db.immediate_transaction() as conn:
        _ensure_table(conn)
        row = conn.execute("SELECT status FROM workflow_executions WHERE id = ?", (execution_id,)).fetchone()
        if row is None:
            raise NotFoundError("execution %s not found" % execution_id)
        if row["status"] != "queued":
            return False
        conn.execute("UPDATE workflow_executions SET status = 'running', started_at = ?, heartbeat_at = ? WHERE id = ? AND status = 'queued'", (now_iso, now_iso, execution_id))
        updated = conn.execute("SELECT status FROM workflow_executions WHERE id = ?", (execution_id,)).fetchone()
        return updated is not None and updated["status"] == "running"


_FINISHED_STATUSES = ("succeeded", "failed", "unknown", "cancelled")


def record_success(db, execution_id, result):
    """Record a successful execution outcome.

    The write is a single immediate transaction: either every field lands or
    none of it does. A second call on an already-finished execution is a no-op
    and never raises, so a crash-retry cannot corrupt the stored result.
    """
    now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with db.immediate_transaction() as conn:
        _ensure_table(conn)
        existing = conn.execute(
            "SELECT status FROM workflow_executions WHERE id = ?", (execution_id,)).fetchone()
        if existing is not None and existing["status"] in _FINISHED_STATUSES:
            return
        conn.execute(
            "UPDATE workflow_executions SET status = 'succeeded', result_json = ?, "
            "workflow_id = COALESCE(?, workflow_id), finished_at = ?, updated_at = ? "
            "WHERE id = ? AND status NOT IN ('succeeded', 'failed', 'unknown', 'cancelled')",
            (json.dumps(redact_data(result), sort_keys=True), result.get("workflow_id"),
             now_iso, now_iso, execution_id))


def record_failure(db, execution_id, exc, failure_code=None):
    from .failure_codes import PLATFORM_TO_FAILURE
    if failure_code is None:
        failure_code = PLATFORM_TO_FAILURE.get(type(exc).__name__, "UNKNOWN_ERROR")
    error_json = json.dumps({"type": type(exc).__name__, "message": redact_text(str(exc))}, sort_keys=True)
    now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with db.immediate_transaction() as conn:
        _ensure_table(conn)
        existing = conn.execute(
            "SELECT status FROM workflow_executions WHERE id = ?", (execution_id,)).fetchone()
        if existing is not None and existing["status"] in _FINISHED_STATUSES:
            return
        conn.execute(
            "UPDATE workflow_executions SET status = 'failed', failure_code = ?, "
            "error_json = ?, finished_at = ?, updated_at = ? "
            "WHERE id = ? AND status NOT IN ('succeeded', 'failed', 'unknown', 'cancelled')",
            (failure_code, error_json, now_iso, now_iso, execution_id))


def record_unknown(db, execution_id, reason):
    now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with db.immediate_transaction() as conn:
        _ensure_table(conn)
        conn.execute("UPDATE workflow_executions SET status = 'unknown', error_json = ?, finished_at = ?, updated_at = ? WHERE id = ?", (json.dumps({"reason": redact_text(reason)}, sort_keys=True), now_iso, now_iso, execution_id))
        conn.commit()


def _record_invalid_request(db, execution_id, errors):
    # Refuse a bad request through the same failure fields as other failures,
    # without claiming the row first. Compare-and-set keeps one winner.
    exc = KeyError("; ".join(redact_text(str(item)) for item in errors))
    failure_code = PLATFORM_TO_FAILURE.get(type(exc).__name__, "UNKNOWN_ERROR")
    error_json = json.dumps({"type": type(exc).__name__, "message": redact_text(str(exc))}, sort_keys=True)
    now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with db.immediate_transaction() as conn:
        _ensure_table(conn)
        row = conn.execute("SELECT status FROM workflow_executions WHERE id = ?", (execution_id,)).fetchone()
        if row is None:
            raise NotFoundError("execution %s not found" % execution_id)
        cursor = conn.execute(
            "UPDATE workflow_executions SET status = 'failed', failure_code = ?, error_json = ?, finished_at = ?, updated_at = ? WHERE id = ? AND status IN ('queued', 'running')",
            (failure_code, error_json, now_iso, now_iso, execution_id),
        )
        if cursor.rowcount == 0:
            raise ConflictError("execution not in queued status")
        conn.commit()
    return get_execution(db, execution_id)


def run_execution(db, execution_id, runner=None, claimed=False):
    row = get_execution(db, execution_id)
    operation_name = row.get("operation") or "workflow.execution"
    operation = get_operation(operation_name)
    request = json.loads(row["request_json"]) if row["request_json"] else {}
    domain = row["domain"]
    if runner is None:
        # The real path validates through the operation before any claim.
        errors = operation.validate(request)
        if errors:
            if claimed or row["status"] == "queued":
                return _record_invalid_request(db, execution_id, errors)
            raise ConflictError("execution not in queued status")
    if not claimed:
        won = claim_execution(db, execution_id)
        if not won:
            raise ConflictError("execution not in queued status")
    try:
        result = operation.run(
            {"domain": domain, "runner": runner, "execution_id": execution_id, "db": db},
            request,
        )
        if not isinstance(result, dict):
            result = {}
        if operation.name == "workflow.execution":
            _save_problem_workflow_row(db, execution_id, result)
        record_success(db, execution_id, result)
        return get_execution(db, execution_id)
    except (KeyboardInterrupt, SystemExit):
        raise
    except Exception as exc:
        record_failure(db, execution_id, exc)
        return get_execution(db, execution_id)


def retry_run(db, execution_id, actor_id, max_attempts=None):
    # All inside one immediate_transaction. No second transaction, no gate call.
    with db.immediate_transaction() as conn:
        _ensure_table(conn)
        row = conn.execute("SELECT * FROM workflow_executions WHERE id = ?", (execution_id,)).fetchone()
        # row missing: clear error
        if row is None:
            raise PlatformError("execution %s not found" % execution_id)
        current_status = row["status"]
        # status not failed: refuse queued, running, succeeded, cancelled; unknown needs reconcile
        if current_status != "failed":
            raise PlatformError("retry_run not allowed from status '%s'. Only failed executions may be retried. Unknown outcomes must be reconciled, not retried." % current_status)
        current_attempts = row["attempt_count"]
        current_max = row["max_attempts"]
        effective_max = max_attempts if max_attempts is not None else current_max
        # attempt_count >= effective_max: clear refusal with the numbers
        if current_attempts >= effective_max:
            raise PlatformError("Retry limit exceeded: %d / %d attempts" % (current_attempts, effective_max))
        # conditional UPDATE attempt_count = attempt_count + 1, status = queued, WHERE id = ? AND status = 'failed'
        new_attempts = current_attempts + 1
        cursor = conn.execute(
            "UPDATE workflow_executions SET attempt_count = ?, status = 'queued', updated_at = ? WHERE id = ? AND status = 'failed'",
            (new_attempts, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), execution_id),
        )
        if cursor.rowcount == 0:
            raise PlatformError("Concurrent retry: execution no longer in failed state")
        # one commit through the context manager - nothing written before every check passes
    # call run_execution outside the transaction, as before
    return run_execution(db, execution_id)

def retry_unknown_execution(db, execution_id, actor_id, confirm=False, max_attempts=None, **kwargs):
    """Retry an execution that ended in ``unknown`` status.

    Moving an unknown outcome to a retry is destructive: the operator must
    explicitly confirm it.  Without ``confirm=True`` (or ``confirmed=True``)
    the function refuses and leaves the row untouched.  When confirmed, the
    row is first moved to ``failed`` and then retried through ``retry_run``.
    """
    if kwargs.get("confirmed") is not None:
        confirm = bool(confirm or kwargs.get("confirmed"))
    if not confirm:
        raise PlatformError(
            "retrying an unknown execution requires explicit confirmation "
            "(pass confirm=True)")
    with db.immediate_transaction() as conn:
        _ensure_table(conn)
        row = conn.execute(
            "SELECT * FROM workflow_executions WHERE id = ?", (execution_id,)).fetchone()
        if row is None:
            raise PlatformError("execution %s not found" % execution_id)
        if row["status"] != "unknown":
            raise PlatformError(
                "retry_unknown_execution requires an unknown execution, "
                "got %r" % row["status"])
        require_project_admin(db, row["project_id"], actor_id)
        now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        conn.execute(
            "UPDATE workflow_executions SET status = 'failed', "
            "failure_code = COALESCE(failure_code, 'INTERRUPTED'), "
            "error_json = COALESCE(error_json, ?), updated_at = ? "
            "WHERE id = ? AND status = 'unknown'",
            (json.dumps({"reason": "confirmed retry of unknown outcome"},
                        sort_keys=True), now_iso, execution_id))
    return retry_run(db, execution_id, actor_id, max_attempts=max_attempts)


# Aliases for callers that use a different but equivalent name.
retry_unknown = retry_unknown_execution
retry_unknown_run = retry_unknown_execution
retry_from_unknown = retry_unknown_execution
reconcile_and_retry_unknown = retry_unknown_execution


def recover_stale_executions(db, timeout_seconds=300.0, now=None, project_id=None):
    if now is None:
        now = time.time()
    cutoff = now - timeout_seconds
    cutoff_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(cutoff))
    with db.immediate_transaction() as conn:
        _ensure_table(conn)
        if project_id is None:
            rows = conn.execute("SELECT id FROM workflow_executions WHERE status = 'running' AND heartbeat_at < ?", (cutoff_iso,)).fetchall()
        else:
            rows = conn.execute("SELECT id FROM workflow_executions WHERE status = 'running' AND heartbeat_at < ? AND project_id = ?", (cutoff_iso, project_id)).fetchall()
        changed_ids = [r["id"] for r in rows]
        if changed_ids:
            for eid in changed_ids:
                conn.execute("UPDATE workflow_executions SET status = 'unknown', error_json = ?, finished_at = ?, updated_at = ? WHERE id = ? AND status = 'running'", (json.dumps({"reason": "stale heartbeat"}, sort_keys=True), time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), eid))
        conn.commit()
    return changed_ids


def get_execution(db, execution_id):
    with db.immediate_transaction() as conn:
        _ensure_table(conn)
        row = conn.execute("SELECT * FROM workflow_executions WHERE id = ?", (execution_id,)).fetchone()
        if row is None:
            raise NotFoundError("execution %s not found" % execution_id)
        parent_id = dict(row).get("parent_execution_id")
        return {"id": row["id"], "parent_execution_id": parent_id, "project_id": row["project_id"], "workflow_id": row["workflow_id"], "actor_id": row["actor_id"], "domain": row["domain"], "operation": row["operation"], "status": row["status"], "failure_code": row["failure_code"], "attempt_count": row["attempt_count"], "max_attempts": row["max_attempts"], "idempotency_key": row["idempotency_key"], "request_json": row["request_json"], "result_json": row["result_json"], "error_json": row["error_json"], "progress_json": row["progress_json"], "created_at": row["created_at"], "updated_at": row["updated_at"], "started_at": row["started_at"], "heartbeat_at": row["heartbeat_at"], "finished_at": row["finished_at"]}


def list_executions(db, project_reference, status=None, limit=50, offset=0):
    with db.immediate_transaction() as conn:
        _ensure_table(conn)
        sql = "SELECT * FROM workflow_executions WHERE project_id = ?"
        params = [project_reference]
        if status is not None:
            sql += " AND status = ?"
            params.append(status)
        sql += " ORDER BY created_at DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])
        rows = conn.execute(sql, params).fetchall()
        return [{"id": row["id"], "project_id": row["project_id"], "workflow_id": row["workflow_id"], "actor_id": row["actor_id"], "domain": row["domain"], "operation": row["operation"], "status": row["status"], "failure_code": row["failure_code"], "attempt_count": row["attempt_count"], "max_attempts": row["max_attempts"], "idempotency_key": row["idempotency_key"], "request_json": row["request_json"], "result_json": row["result_json"], "error_json": row["error_json"], "progress_json": row["progress_json"], "parent_execution_id": dict(row).get("parent_execution_id"), "created_at": row["created_at"], "updated_at": row["updated_at"], "started_at": row["started_at"], "heartbeat_at": row["heartbeat_at"], "finished_at": row["finished_at"]} for row in rows]


def list_execution_children(db, execution_id, limit=200):
    """Return the direct child executions of *execution_id*."""
    with db.immediate_transaction() as conn:
        _ensure_table(conn)
        rows = conn.execute(
            "SELECT id, operation, status, attempt_count, created_at "
            "FROM workflow_executions WHERE parent_execution_id = ? "
            "ORDER BY created_at ASC, id ASC LIMIT ?",
            (execution_id, limit)).fetchall()
        return [{"id": row["id"], "operation": row["operation"],
                 "status": row["status"], "attempt_count": row["attempt_count"],
                 "created_at": row["created_at"]} for row in rows]


def require_project_admin(db, project_reference, actor_id):
    """Return project id when actor is owner or admin; raise ForbiddenError otherwise."""
    if not _valid_project_reference_shape(project_reference):
        raise ValidationError("project reference must be a project id or slug")
    with db.transaction() as conn:
        user = conn.execute("SELECT * FROM users WHERE id = ?", (actor_id,)).fetchone()
        if user is None:
            user = conn.execute("SELECT * FROM users WHERE username = ? COLLATE NOCASE", (actor_id,)).fetchone()
        if user is None:
            raise ForbiddenError("authentication is required")
        project = conn.execute("SELECT * FROM projects WHERE id = ? OR slug = ? COLLATE NOCASE", (project_reference, project_reference)).fetchone()
        if project is None:
            raise NotFoundError("project %s not found" % project_reference)
        if project["owner_id"] == user["id"]:
            return project["id"]
        member_role = conn.execute("SELECT role FROM project_members WHERE project_id = ? AND user_id = ?", (project["id"], user["id"])).fetchone()
        if member_role is None or member_role["role"] not in ("admin", "owner"):
            raise ForbiddenError("insufficient project permission")
        return project["id"]
