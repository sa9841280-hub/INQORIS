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

__all__ = ["start_execution", "complete_execution", "STABLE_CONFLICT_CODE"]


STABLE_CONFLICT_CODE = "ERR_DIFFERENT_PAYLOAD"


def _ensure_table(conn) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS workflow_execution_keys ("
        "scope_id TEXT NOT NULL, execution_type TEXT NOT NULL, key TEXT NOT NULL, "
        "request_hash TEXT NOT NULL, status TEXT NOT NULL, "
        "response_json TEXT, created_at REAL NOT NULL, "
        "expires_at REAL NOT NULL, PRIMARY KEY (scope_id, execution_type, key))"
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
                "(scope_id, execution_type, key, request_hash, status, "
                "response_json, created_at, expires_at) "
                "VALUES (?, ?, ?, ?, 'in_progress', NULL, ?, ?)",
                (scope_id, execution_type, idempotency_key, request_hash, now, expires),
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
