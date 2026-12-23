"""Bootstrap for the Phase 16/17 extension registry and execution tables.

The extension registry has its own schema version. It does not change the
platform schema (24) or the agent schema (1), so an existing database upgrades
by creating tables and adding columns.

ADR-016 and ADR-017 record the scope.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Any

EXTENSION_SCHEMA_VERSION = 4
EXTENSION_SCHEMA_TABLE = "extension_schema_migrations"

_TABLES_V1 = (
    """
    CREATE TABLE IF NOT EXISTS extensions (
        id TEXT PRIMARY KEY,
        org_id TEXT NOT NULL,
        name TEXT NOT NULL,
        version TEXT NOT NULL,
        manifest_version TEXT NOT NULL,
        kind TEXT NOT NULL,
        trust_level TEXT NOT NULL,
        description TEXT NOT NULL,
        capabilities_json TEXT NOT NULL,
        permissions_json TEXT NOT NULL,
        config_json TEXT NOT NULL,
        config_schema_json TEXT NOT NULL,
        integration_json TEXT NOT NULL,
        manifest_json TEXT NOT NULL,
        manifest_digest TEXT NOT NULL,
        status TEXT NOT NULL,
        created_by TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        activated_at TEXT,
        deactivated_at TEXT,
        UNIQUE (org_id, name, version)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_extensions_org ON extensions(org_id)",
    "CREATE INDEX IF NOT EXISTS idx_extensions_status "
    "ON extensions(org_id, status)",
)

_TABLES_V2 = (
    # Execution records: one row per supervised run.
    """
    CREATE TABLE IF NOT EXISTS extension_executions (
        id TEXT PRIMARY KEY,
        org_id TEXT NOT NULL,
        extension_id TEXT NOT NULL,
        actor_id TEXT,
        capability TEXT NOT NULL,
        permission TEXT NOT NULL,
        status TEXT NOT NULL,
        correlation_id TEXT,
        started_at TEXT NOT NULL,
        finished_at TEXT,
        duration_ms INTEGER,
        input_bytes INTEGER NOT NULL DEFAULT 0,
        output_bytes INTEGER NOT NULL DEFAULT 0,
        worker_pid INTEGER,
        error_code TEXT,
        error_message TEXT,
        result_json TEXT,
        findings_count INTEGER NOT NULL DEFAULT 0,
        quota_decision TEXT
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_ext_exec_org ON extension_executions(org_id)",
    "CREATE INDEX IF NOT EXISTS idx_ext_exec_ext ON extension_executions(extension_id)",
    "CREATE INDEX IF NOT EXISTS idx_ext_exec_status ON extension_executions(status)",
    # Per-organization quota counters (rolling window bookkeeping is done in
    # memory; this table stores durable limits and last-reset markers).
    """
    CREATE TABLE IF NOT EXISTS extension_quotas (
        org_id TEXT PRIMARY KEY,
        max_concurrent INTEGER NOT NULL DEFAULT 4,
        max_per_minute INTEGER NOT NULL DEFAULT 60,
        max_duration_seconds INTEGER NOT NULL DEFAULT 30,
        max_input_bytes INTEGER NOT NULL DEFAULT 1048576,
        max_output_bytes INTEGER NOT NULL DEFAULT 1048576,
        updated_at TEXT NOT NULL
    )
    """,
    # Trusted signer registry (configuration may also come from env).
    """
    CREATE TABLE IF NOT EXISTS extension_trusted_signers (
        key_id TEXT PRIMARY KEY,
        secret TEXT NOT NULL,
        label TEXT,
        created_at TEXT NOT NULL,
        revoked_at TEXT
    )
    """,
)

_TABLES_V3 = (
    # Cross-process quota leases: one row per in-flight execution.
    """
    CREATE TABLE IF NOT EXISTS extension_quota_leases (
        id TEXT PRIMARY KEY,
        org_id TEXT NOT NULL,
        extension_id TEXT NOT NULL,
        execution_id TEXT,
        acquired_at REAL NOT NULL,
        expires_at REAL NOT NULL,
        released_at REAL,
        duration_ms INTEGER
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_ext_quota_leases_org "
    "ON extension_quota_leases(org_id, released_at, expires_at)",
    "CREATE INDEX IF NOT EXISTS idx_ext_quota_leases_exec "
    "ON extension_quota_leases(execution_id)",
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _add_column(conn: Any, table: str, column: str, decl: str) -> None:
    try:
        conn.execute("ALTER TABLE %s ADD COLUMN %s %s" % (table, column, decl))
    except sqlite3.OperationalError as exc:
        # Column already exists: safe to ignore.
        if "duplicate column" not in str(exc).lower():
            raise


def extension_schema_version(db: Any) -> int:
    with db.transaction() as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS " + EXTENSION_SCHEMA_TABLE + " "
            "(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
        )
        row = conn.execute(
            "SELECT MAX(version) AS version FROM " + EXTENSION_SCHEMA_TABLE
        ).fetchone()
        if row is None or row["version"] is None:
            return 0
        return int(row["version"])


def ensure_extension_schema(db: Any) -> int:
    """Create the registry/execution tables once. Safe to call on every request."""
    with db.transaction() as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS " + EXTENSION_SCHEMA_TABLE + " "
            "(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
        )
        row = conn.execute(
            "SELECT MAX(version) AS version FROM " + EXTENSION_SCHEMA_TABLE
        ).fetchone()
        current = 0 if row is None or row["version"] is None else int(row["version"])

        if current < 1:
            for statement in _TABLES_V1:
                conn.execute(statement)
            conn.execute(
                "INSERT INTO " + EXTENSION_SCHEMA_TABLE + " (version, applied_at) "
                "VALUES (?, ?)", (1, _now()),
            )
            current = 1

        if current < 2:
            # Add signature columns to extensions.
            _add_column(conn, "extensions", "trust_state",
                        "TEXT NOT NULL DEFAULT 'unsigned'")
            _add_column(conn, "extensions", "signer_key_id", "TEXT")
            for statement in _TABLES_V2:
                conn.execute(statement)
            conn.execute(
                "INSERT INTO " + EXTENSION_SCHEMA_TABLE + " (version, applied_at) "
                "VALUES (?, ?)", (2, _now()),
            )
            current = 2

        if current < 3:
            for statement in _TABLES_V3:
                conn.execute(statement)
            conn.execute(
                "INSERT INTO " + EXTENSION_SCHEMA_TABLE + " (version, applied_at) "
                "VALUES (?, ?)", (3, _now()),
            )
            current = 3

        if current < 4:
            _add_column(conn, "extension_trusted_signers", "key_type",
                        "TEXT NOT NULL DEFAULT 'hmac'")
            conn.execute(
                "INSERT INTO " + EXTENSION_SCHEMA_TABLE + " (version, applied_at) "
                "VALUES (?, ?)", (4, _now()),
            )
            current = 4

    return current
