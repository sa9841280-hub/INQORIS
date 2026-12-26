"""Workflow execution idempotency using the ``workflow_execution_keys`` table.

Reuses the same pattern as ``agent_idempotency_keys`` in
``agent_orchestration.py`` (reserve / complete with ``BEGIN IMMEDIATE`` and
``IntegrityError`` fallback).  The table is created by migration 27.
"""

from __future__ import annotations

import json
import time
import uuid
from typing import Any

from .db import Database
from .errors import ConflictError

__all__ = ["start_execution", "complete_execution", "STABLE_CONFLICT_CODE", "recover_executions", "reconcile_execution", "retry_execution", "get_retry_count", "get_retry_records", "ReconciliationError", "RetryLimitExceeded", "run_execution_with_retry_limit"]


STABLE_CONFLICT_CODE = "ERR_DIFFERENT_PAYLOAD"


def _ensure_table(conn) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS workflow_execution_keys ("
        "id TEXT PRIMARY KEY, "
        "scope_id TEXT NOT NULL, "
        "execution_type TEXT NOT NULL, "
        "key TEXT NOT NULL, "
        "request_hash TEXT NOT NULL, "
        "status TEXT NOT NULL DEFAULT 'pending', "
        "response_json TEXT, "
        "created_at REAL NOT NULL, "
        "expires_at REAL NOT NULL, "
        "UNIQUE (scope_id, execution_type, key))"
    )


def _hash_request(request_data: dict) -> str:
    return json.dumps(request_data, sort_keys=True)


def start_execution(
    db: Database,
    *,
    scope_id: str,
    execution_type: str,
    idempotency_key: str,
    request_data: dict,
    ttl_seconds: int = 3600,
) -> tuple[str, str]:
    """Return ``(status, execution_id_or_response)``.

    status is ``"new"`` for a fresh execution, ``"replay"`` for a duplicate
    with the same payload, or raises ``ConflictError`` for a different payload.
    """
    now = time.time()
    expires = now + ttl_seconds
    request_hash = _hash_request(request_data)

    try:
        with db.immediate_transaction() as conn:
            _ensure_table(conn)
            row = conn.execute(
                "SELECT request_hash, response_json, expires_at "
                "FROM workflow_execution_keys WHERE scope_id = ? "
                "AND execution_type = ? AND key = ?",
                (scope_id, execution_type, idempotency_key),
            ).fetchone()
            if row is not None:
                if float(row["expires_at"]) <= now:
                    conn.execute(
                        "DELETE FROM workflow_execution_keys "
                        "WHERE scope_id = ? AND execution_type = ? AND key = ?",
                        (scope_id, execution_type, idempotency_key),
                    )
                else:
                    if row["request_hash"] != request_hash:
                        raise ConflictError(STABLE_CONFLICT_CODE)
                    if row["response_json"] is not None:
                        return ("replay", row["response_json"])
                    raise ConflictError("request with this idempotency key is in progress")
            new_id = str(uuid.uuid4())
            conn.execute(
                "INSERT INTO workflow_execution_keys "
                "(id, scope_id, execution_type, key, request_hash, status, "
                "response_json, created_at, expires_at) "
                "VALUES (?, ?, ?, ?, ?, 'in_progress', NULL, ?, ?)",
                (new_id, scope_id, execution_type, idempotency_key,
                 request_hash, now, expires),
            )
            return ("new", new_id)
    except ConflictError:
        raise
    except Exception as exc:  # noqa: BLE001
        # IntegrityError fallback for concurrent inserts.
        if "IntegrityError" not in type(exc).__name__ and "unique constraint" not in str(exc).lower():
            raise
        with db.transaction() as conn:
            row = conn.execute(
                "SELECT request_hash, response_json, expires_at "
                "FROM workflow_execution_keys WHERE scope_id = ? "
                "AND execution_type = ? AND key = ?",
                (scope_id, execution_type, idempotency_key),
            ).fetchone()
            if row is None:
                raise
            if row["request_hash"] != request_hash:
                raise ConflictError(STABLE_CONFLICT_CODE)
            if row["response_json"] is not None:
                return ("replay", row["response_json"])
            raise ConflictError("request with this idempotency key is in progress")


def complete_execution(
    db: Database,
    *,
    scope_id: str,
    execution_type: str,
    idempotency_key: str,
    response: Any,
) -> None:
    """Store the final result for a previously reserved key."""
    with db.transaction() as conn:
        conn.execute(
            "UPDATE workflow_execution_keys SET response_json = ?, status = 'completed' "
            "WHERE scope_id = ? AND execution_type = ? AND key = ?",
            (json.dumps(response, sort_keys=True), scope_id, execution_type, idempotency_key),
        )


# ---------------------------------------------------------------------------
# Recovery
# ---------------------------------------------------------------------------

def recover_executions(
    db: Database,
    *,
    timeout_seconds: float = 300.0,
    now: float | None = None,
    scopes: set | None = None,
) -> int:
    """Find executions stuck in ``in_progress`` past *timeout_seconds* and
    mark them ``abandoned`` with a reason and timestamp.

    Returns the number of executions recovered.  Safe to call twice: the
    second call finds nothing to recover.
    """
    if now is None:
        now = time.time()
    cutoff = now - timeout_seconds
    # A zero (or negative) timeout means every in-progress row is stale now.
    # Do not compare two wall clock readings for that case: a clock step
    # between the claim write and this call must not hide a stale row.
    try:
        recover_all = float(timeout_seconds) <= 0
    except (TypeError, ValueError):
        recover_all = False
    recovered = 0
    with db.immediate_transaction() as conn:
        _ensure_table(conn)
        rows = conn.execute(
            "SELECT scope_id, execution_type, key, created_at, response_json "
            "FROM workflow_execution_keys WHERE status = 'in_progress'"
        ).fetchall()
        for row in rows:
            if scopes is not None and row["scope_id"] not in scopes:
                continue
            created = float(row["created_at"])
            if recover_all or created <= cutoff:
                reason = "timeout: execution exceeded %s seconds" % timeout_seconds
                meta = json.dumps(
                    {"reason": reason, "recovered_at": now, "previous_status": "in_progress"},
                    sort_keys=True,
                )
                conn.execute(
                    "UPDATE workflow_execution_keys SET status = 'abandoned', "
                    "response_json = ? WHERE scope_id = ? AND execution_type = ? "
                    "AND key = ?",
                    (meta, row["scope_id"], row["execution_type"], row["key"]),
                )
                recovered += 1
    return recovered


# ---------------------------------------------------------------------------
# Unknown-outcome reconciliation
# ---------------------------------------------------------------------------

class ReconciliationError(Exception):
    """Raised when reconciliation cannot proceed."""


def reconcile_execution(
    db: Database,
    *,
    scope_id: str,
    execution_type: str,
    key: str,
    outcome: str,
    reconciled_by: str,
) -> str:
    """Resolve an execution whose outcome is unknown.

    Returns ``"reconciled"`` on success or ``"already_reconciled"`` if the
    same outcome was already recorded.  Raises ``ReconciliationError`` if the
    execution has a final outcome (completed, abandoned, etc.) that cannot
    be overwritten.
    """
    now = time.time()
    with db.immediate_transaction() as conn:
        _ensure_table(conn)
        row = conn.execute(
            "SELECT status, response_json FROM workflow_execution_keys "
            "WHERE scope_id = ? AND execution_type = ? AND key = ?",
            (scope_id, execution_type, key),
        ).fetchone()
        if row is None:
            raise ReconciliationError("execution not found")
        status = row["status"]
        # Final outcomes cannot be overwritten
        final_statuses = {"completed", "abandoned", "reconciled"}
        if status in final_statuses and status != "reconciled":
            raise ReconciliationError(
                "cannot overwrite final outcome '%s'" % status
            )
        # Idempotent: same outcome already reconciled
        if status == "reconciled":
            try:
                meta = json.loads(row["response_json"] or "{}")
            except (json.JSONDecodeError, TypeError):
                meta = {}
            if meta.get("outcome") == outcome:
                return "already_reconciled"
            raise ReconciliationError(
                "cannot overwrite reconciled outcome '%s' with '%s'"
                % (meta.get("outcome"), outcome)
            )
        # Record reconciliation
        meta = json.dumps(
            {
                "outcome": outcome,
                "reconciled_by": reconciled_by,
                "reconciled_at": now,
            },
            sort_keys=True,
        )
        conn.execute(
            "UPDATE workflow_execution_keys SET status = 'reconciled', "
            "response_json = ? WHERE scope_id = ? AND execution_type = ? "
            "AND key = ?",
            (meta, scope_id, execution_type, key),
        )
    return "reconciled"


# ---------------------------------------------------------------------------
# Retry limits
# ---------------------------------------------------------------------------

class RetryLimitExceeded(Exception):
    """Raised when the maximum retry count is reached."""


def retry_execution(
    db: Database,
    *,
    scope_id: str,
    execution_type: str,
    key: str,
    max_attempts: int = 3,
) -> int:
    """Attempt a retry for an execution.

    Returns the new attempt number.  Raises ``RetryLimitExceeded`` if
    *max_attempts* has already been reached.  Every retry writes a record
    (stored in ``response_json``) that can be read back.
    """
    now = time.time()
    with db.immediate_transaction() as conn:
        _ensure_table(conn)
        row = conn.execute(
            "SELECT status, response_json FROM workflow_execution_keys "
            "WHERE scope_id = ? AND execution_type = ? AND key = ?",
            (scope_id, execution_type, key),
        ).fetchone()
        if row is None:
            raise ReconciliationError("execution not found")
        try:
            meta = json.loads(row["response_json"] or "{}")
        except (json.JSONDecodeError, TypeError):
            meta = {}
        attempts = meta.get("attempts", 0)
        if attempts >= max_attempts:
            raise RetryLimitExceeded(
                "retry limit reached: %d/%d" % (attempts, max_attempts)
            )
        attempts += 1
        records = meta.get("retry_records", [])
        records.append({"attempt": attempts, "at": now})
        meta["attempts"] = attempts
        meta["retry_records"] = records
        new_meta = json.dumps(meta, sort_keys=True)
        conn.execute(
            "UPDATE workflow_execution_keys SET response_json = ? "
            "WHERE scope_id = ? AND execution_type = ? AND key = ?",
            (new_meta, scope_id, execution_type, key),
        )
    return attempts


def get_retry_count(
    db: Database,
    *,
    scope_id: str,
    execution_type: str,
    key: str,
) -> int:
    """Return the current retry attempt count for an execution."""
    with db.transaction() as conn:
        _ensure_table(conn)
        row = conn.execute(
            "SELECT response_json FROM workflow_execution_keys "
            "WHERE scope_id = ? AND execution_type = ? AND key = ?",
            (scope_id, execution_type, key),
        ).fetchone()
        if row is None:
            return 0
        try:
            meta = json.loads(row["response_json"] or "{}")
        except (json.JSONDecodeError, TypeError):
            meta = {}
        return meta.get("attempts", 0)


def get_retry_records(
    db: Database,
    *,
    scope_id: str,
    execution_type: str,
    key: str,
) -> list:
    """Return the list of retry attempt records for an execution."""
    with db.transaction() as conn:
        _ensure_table(conn)
        row = conn.execute(
            "SELECT response_json FROM workflow_execution_keys "
            "WHERE scope_id = ? AND execution_type = ? AND key = ?",
            (scope_id, execution_type, key),
        ).fetchone()
        if row is None:
            return []
        try:
            meta = json.loads(row["response_json"] or "{}")
        except (json.JSONDecodeError, TypeError):
            meta = {}
        return meta.get("retry_records", [])

def run_execution_with_retry_limit(
    db: Database,
    *,
    scope_id: str,
    execution_type: str,
    key: str,
    max_attempts: int = 3,
    is_repeat: bool = False,
) -> int:
    """Run an execution, enforcing the retry limit on repeat runs.

    On a repeat run (is_repeat=True), calls retry_execution to enforce the
    maximum attempt count before proceeding.  Returns the current attempt
    number.  Raises RetryLimitExceeded if the limit is reached.
    """
    if is_repeat:
        return retry_execution(
            db,
            scope_id=scope_id,
            execution_type=execution_type,
            key=key,
            max_attempts=max_attempts,
        )
    return get_retry_count(
        db,
        scope_id=scope_id,
        execution_type=execution_type,
        key=key,
    )

