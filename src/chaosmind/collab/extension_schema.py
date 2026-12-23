"""Bootstrap for the Phase 16 extension registry tables.

The extension registry has its own schema version, like the agent schema in
ADR-014. It does not change the platform schema (24) or the agent schema (1),
so an existing database upgrades by creating two tables and nothing else.

ADR-016 records why the registry uses a separate version table.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

EXTENSION_SCHEMA_VERSION = 1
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


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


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
    """Create the registry tables once. Safe to call on every request."""
    with db.transaction() as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS " + EXTENSION_SCHEMA_TABLE + " "
            "(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
        )
        row = conn.execute(
            "SELECT MAX(version) AS version FROM " + EXTENSION_SCHEMA_TABLE
        ).fetchone()
        current = 0 if row is None or row["version"] is None else int(row["version"])
        if current >= EXTENSION_SCHEMA_VERSION:
            return current
        for statement in _TABLES_V1:
            conn.execute(statement)
        conn.execute(
            "INSERT INTO " + EXTENSION_SCHEMA_TABLE + " (version, applied_at) "
            "VALUES (?, ?)",
            (EXTENSION_SCHEMA_VERSION, _now()),
        )
    return EXTENSION_SCHEMA_VERSION
