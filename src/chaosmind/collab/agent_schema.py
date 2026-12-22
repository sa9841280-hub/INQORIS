"""Phase 15 multi-agent schema bootstrap.

The platform schema (``schema_migrations``) stays at version 24. Phase 15
storage is created by this module through an idempotent, versioned bootstrap
with its own ``agent_schema_migrations`` table. Migration 25 is deliberately
not added to ``migrations.py``: the documented platform schema version is a
compatibility surface used by health checks, clients and released tests, and
Phase 15 tables do not change any existing table, column or query.

See ``architecture/ADR-014-AGENT-SCHEMA-BOOTSTRAP.md``.
"""

from __future__ import annotations

from typing import Any, List, Tuple

AGENT_SCHEMA_VERSION = 1

AGENT_SCHEMA_MIGRATIONS: List[Tuple[int, str, str]] = [
    (
        1,
        "phase 15 multi-agent registry, orchestration and evidence tables",
        """
        INSERT OR IGNORE INTO users (id, username, email, display_name, bio, password_hash, password_salt, password_iterations, is_active, created_at, updated_at) VALUES ('system:agent-registry', 'agent-registry', 'system@agent-registry.invalid', 'Agent registry system principal', '', '', '', 0, 1, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z');

        CREATE TABLE IF NOT EXISTS agents (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL UNIQUE COLLATE NOCASE,
            role TEXT NOT NULL CHECK (role IN ('researcher','analyst','experimenter','critic','synthesizer')),
            version TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            capabilities_json TEXT NOT NULL DEFAULT '[]',
            task_types_json TEXT NOT NULL DEFAULT '[]',
            domains_json TEXT NOT NULL DEFAULT '[]',
            input_contract_json TEXT NOT NULL DEFAULT '{}',
            output_contract_json TEXT NOT NULL DEFAULT '{}',
            adapter_id TEXT NOT NULL,
            provider TEXT NOT NULL DEFAULT 'deterministic',
            model_id TEXT,
            deterministic INTEGER NOT NULL DEFAULT 1,
            permissions_json TEXT NOT NULL DEFAULT '[]',
            limits_json TEXT NOT NULL DEFAULT '{}',
            status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','inactive')),
            created_by TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            deactivated_at TEXT,
            is_builtin INTEGER NOT NULL DEFAULT 0,
            version_number INTEGER NOT NULL DEFAULT 1
        );
        CREATE INDEX IF NOT EXISTS idx_agents_role_status ON agents(role, status);

        CREATE TABLE IF NOT EXISTS agent_runs (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            investigation_id TEXT REFERENCES investigations(id) ON DELETE SET NULL,
            objective TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'created' CHECK (status IN ('created','running','paused','completed','failed','cancelled')),
            limits_json TEXT NOT NULL,
            seed INTEGER NOT NULL DEFAULT 0,
            config_fingerprint TEXT NOT NULL,
            auto_synthesize INTEGER NOT NULL DEFAULT 1,
            resume_count INTEGER NOT NULL DEFAULT 0,
            cancel_reason TEXT,
            result_json TEXT,
            report_markdown TEXT,
            result_digest TEXT,
            error_json TEXT,
            created_by TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL,
            started_at TEXT,
            finished_at TEXT,
            updated_at TEXT NOT NULL,
            version INTEGER NOT NULL DEFAULT 1
        );
        CREATE INDEX IF NOT EXISTS idx_agent_runs_project_status ON agent_runs(project_id, status);

        CREATE TABLE IF NOT EXISTS agent_tasks (
            id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL REFERENCES agent_runs(id) ON DELETE CASCADE,
            parent_task_id TEXT REFERENCES agent_tasks(id) ON DELETE SET NULL,
            agent_id TEXT NOT NULL REFERENCES agents(id),
            role TEXT NOT NULL,
            task_type TEXT NOT NULL,
            title TEXT NOT NULL,
            brief_json TEXT NOT NULL DEFAULT '{}',
            status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','running','completed','failed','timeout','blocked','cancelled')),
            depth INTEGER NOT NULL DEFAULT 1,
            order_index INTEGER NOT NULL,
            attempt INTEGER NOT NULL DEFAULT 0,
            max_attempts INTEGER NOT NULL DEFAULT 2,
            timeout_seconds INTEGER NOT NULL DEFAULT 30,
            result_json TEXT,
            output_json TEXT,
            error_json TEXT,
            duration_ms INTEGER,
            trigger_challenge_id TEXT,
            created_at TEXT NOT NULL,
            started_at TEXT,
            finished_at TEXT,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_agent_tasks_run_status ON agent_tasks(run_id, status);
        CREATE INDEX IF NOT EXISTS idx_agent_tasks_run_order ON agent_tasks(run_id, order_index);

        CREATE TABLE IF NOT EXISTS agent_task_dependencies (
            task_id TEXT NOT NULL REFERENCES agent_tasks(id) ON DELETE CASCADE,
            depends_on_id TEXT NOT NULL REFERENCES agent_tasks(id) ON DELETE CASCADE,
            created_at TEXT NOT NULL,
            PRIMARY KEY (task_id, depends_on_id)
        );

        CREATE TABLE IF NOT EXISTS agent_run_evidence (
            id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL REFERENCES agent_runs(id) ON DELETE CASCADE,
            ref_type TEXT NOT NULL CHECK (ref_type IN ('evidence','experiment','artifact','knowledge','hypothesis','validation','external')),
            ref_id TEXT NOT NULL,
            label TEXT,
            note TEXT,
            source TEXT NOT NULL CHECK (source IN ('user','orchestrator','agent')),
            task_id TEXT REFERENCES agent_tasks(id) ON DELETE SET NULL,
            added_by TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL,
            UNIQUE (run_id, ref_type, ref_id)
        );
        CREATE INDEX IF NOT EXISTS idx_agent_run_evidence_run ON agent_run_evidence(run_id);

        CREATE TABLE IF NOT EXISTS agent_findings (
            id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL REFERENCES agent_runs(id) ON DELETE CASCADE,
            task_id TEXT NOT NULL REFERENCES agent_tasks(id) ON DELETE CASCADE,
            agent_id TEXT NOT NULL REFERENCES agents(id),
            claim_id TEXT,
            statement TEXT NOT NULL,
            rationale TEXT,
            status TEXT NOT NULL DEFAULT 'reported' CHECK (status IN ('reported','supported','contradicted','unresolved','insufficient_evidence','needs_human')),
            confidence REAL NOT NULL DEFAULT 0.0,
            evidence_support_json TEXT NOT NULL DEFAULT '[]',
            evidence_contradict_json TEXT NOT NULL DEFAULT '[]',
            experiment_refs_json TEXT NOT NULL DEFAULT '[]',
            validation_refs_json TEXT NOT NULL DEFAULT '[]',
            assumptions_json TEXT NOT NULL DEFAULT '[]',
            limitations_json TEXT NOT NULL DEFAULT '[]',
            uncertainty_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            status_updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_agent_findings_run ON agent_findings(run_id, created_at);
        CREATE INDEX IF NOT EXISTS idx_agent_findings_task ON agent_findings(task_id);

        CREATE TRIGGER IF NOT EXISTS agent_findings_immutable_content
        BEFORE UPDATE OF statement, claim_id, evidence_support_json, evidence_contradict_json,
                         task_id, agent_id, run_id ON agent_findings
        BEGIN
            SELECT RAISE(ABORT, 'agent finding content is append-only');
        END;

        CREATE TABLE IF NOT EXISTS agent_challenges (
            id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL REFERENCES agent_runs(id) ON DELETE CASCADE,
            finding_id TEXT REFERENCES agent_findings(id) ON DELETE SET NULL,
            raised_by_task TEXT REFERENCES agent_tasks(id) ON DELETE SET NULL,
            raised_by_agent TEXT REFERENCES agents(id) ON DELETE SET NULL,
            kind TEXT NOT NULL CHECK (kind IN ('unsupported_claim','conflicting_evidence','missing_assumption','weak_methodology','incomplete_comparison')),
            argument TEXT NOT NULL,
            target_kind TEXT NOT NULL DEFAULT 'finding' CHECK (target_kind IN ('finding','experiment','comparison','evidence')),
            target_ref TEXT,
            evidence_refs_json TEXT NOT NULL DEFAULT '[]',
            verification_json TEXT NOT NULL DEFAULT '{}',
            status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','accepted','rejected','unresolved')),
            resolution TEXT,
            resolved_by TEXT REFERENCES users(id),
            resolved_at TEXT,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_agent_challenges_run_status ON agent_challenges(run_id, status);
        CREATE INDEX IF NOT EXISTS idx_agent_challenges_finding ON agent_challenges(finding_id);

        CREATE TABLE IF NOT EXISTS agent_messages (
            id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL REFERENCES agent_runs(id) ON DELETE CASCADE,
            task_id TEXT REFERENCES agent_tasks(id) ON DELETE SET NULL,
            sequence INTEGER NOT NULL,
            sender_type TEXT NOT NULL CHECK (sender_type IN ('agent','orchestrator','user')),
            sender_id TEXT NOT NULL,
            recipient_type TEXT NOT NULL CHECK (recipient_type IN ('run','agent','orchestrator','user')),
            recipient_id TEXT,
            kind TEXT NOT NULL CHECK (kind IN ('task_assigned','task_result','finding','evidence_ref','hypothesis','question','contradiction','challenge','review_decision','failure','status')),
            payload_json TEXT NOT NULL DEFAULT '{}',
            evidence_refs_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL,
            UNIQUE (run_id, sequence)
        );
        CREATE INDEX IF NOT EXISTS idx_agent_messages_run ON agent_messages(run_id, sequence);

        CREATE TABLE IF NOT EXISTS agent_execution_events (
            id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL REFERENCES agent_runs(id) ON DELETE CASCADE,
            task_id TEXT,
            agent_id TEXT,
            event TEXT NOT NULL,
            severity TEXT NOT NULL DEFAULT 'info' CHECK (severity IN ('info','warning','error')),
            details_json TEXT NOT NULL DEFAULT '{}',
            actor_id TEXT,
            created_at TEXT NOT NULL,
            sequence INTEGER NOT NULL,
            UNIQUE (run_id, sequence)
        );
        CREATE INDEX IF NOT EXISTS idx_agent_execution_events_run ON agent_execution_events(run_id, sequence);

        CREATE TRIGGER IF NOT EXISTS agent_execution_events_no_update
        BEFORE UPDATE ON agent_execution_events
        BEGIN
            SELECT RAISE(ABORT, 'agent execution history is append-only');
        END;

        CREATE TRIGGER IF NOT EXISTS agent_execution_events_no_delete
        BEFORE DELETE ON agent_execution_events
        BEGIN
            SELECT RAISE(ABORT, 'agent execution history is append-only');
        END;

        CREATE TRIGGER IF NOT EXISTS agent_messages_no_update
        BEFORE UPDATE ON agent_messages
        BEGIN
            SELECT RAISE(ABORT, 'agent messages are append-only');
        END;

        CREATE TRIGGER IF NOT EXISTS agent_messages_no_delete
        BEFORE DELETE ON agent_messages
        BEGIN
            SELECT RAISE(ABORT, 'agent messages are append-only');
        END;
        """,
    ),
]


def _existing_versions(conn: Any) -> set:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS agent_schema_migrations ("
        "version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)"
    )
    return {row[0] for row in conn.execute(
        "SELECT version FROM agent_schema_migrations").fetchall()}


def ensure_agent_schema(db: Any) -> List[int]:
    """Create the Phase 15 tables once. Safe to call on every startup."""
    applied: List[int] = []
    with db.transaction() as conn:
        existing = _existing_versions(conn)
        for version, name, sql in AGENT_SCHEMA_MIGRATIONS:
            if version in existing:
                continue
            conn.executescript(sql)
            conn.execute(
                "INSERT INTO agent_schema_migrations(version, name, applied_at) "
                "VALUES (?, ?, datetime('now'))",
                (version, name),
            )
            applied.append(version)
    return applied


def agent_schema_version(db: Any) -> int:
    with db.transaction() as conn:
        existing = _existing_versions(conn)
    return max(existing) if existing else 0
