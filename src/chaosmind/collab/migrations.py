"""SQLite schema migrations for the collaborative platform.

Each migration is applied once and recorded in ``schema_migrations``.
Migration SQL is plain SQLite DDL executed in order. A migration that needs to
read and rewrite rows lives in ``PYTHON_MIGRATIONS`` instead of SQL. Existing
migrations are never edited after release; add a new numbered migration
instead.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Tuple

from .errors import PlatformError

MIGRATIONS: List[Tuple[int, str, str]] = [
    (
        1,
        "initial collaborative schema",
        """
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            username TEXT NOT NULL UNIQUE COLLATE NOCASE,
            email TEXT NOT NULL UNIQUE COLLATE NOCASE,
            display_name TEXT NOT NULL,
            bio TEXT NOT NULL DEFAULT '',
            password_hash TEXT NOT NULL,
            password_salt TEXT NOT NULL,
            password_iterations INTEGER NOT NULL,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS sessions (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            token_hash TEXT NOT NULL UNIQUE,
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            revoked_at TEXT,
            last_seen_at TEXT
        );

        CREATE TABLE IF NOT EXISTS organizations (
            id TEXT PRIMARY KEY,
            slug TEXT NOT NULL UNIQUE COLLATE NOCASE,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            owner_id TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS organization_members (
            org_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            role TEXT NOT NULL CHECK (role IN ('owner','admin','contributor','viewer')),
            joined_at TEXT NOT NULL,
            PRIMARY KEY (org_id, user_id)
        );

        CREATE TABLE IF NOT EXISTS teams (
            id TEXT PRIMARY KEY,
            org_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            slug TEXT NOT NULL COLLATE NOCASE,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            owner_id TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (org_id, slug)
        );

        CREATE TABLE IF NOT EXISTS team_members (
            team_id TEXT NOT NULL REFERENCES teams(id) ON DELETE CASCADE,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            role TEXT NOT NULL CHECK (role IN ('owner','admin','contributor','viewer')),
            joined_at TEXT NOT NULL,
            PRIMARY KEY (team_id, user_id)
        );

        CREATE TABLE IF NOT EXISTS invitations (
            id TEXT PRIMARY KEY,
            scope_type TEXT NOT NULL CHECK (scope_type IN ('organization','team','project')),
            scope_id TEXT NOT NULL,
            email TEXT NOT NULL COLLATE NOCASE,
            role TEXT NOT NULL,
            token_hash TEXT NOT NULL UNIQUE,
            created_by TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            accepted_at TEXT,
            accepted_by TEXT,
            revoked_at TEXT,
            rejected_at TEXT
        );

        CREATE TABLE IF NOT EXISTS projects (
            id TEXT PRIMARY KEY,
            slug TEXT NOT NULL UNIQUE COLLATE NOCASE,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            owner_id TEXT NOT NULL REFERENCES users(id),
            org_id TEXT REFERENCES organizations(id) ON DELETE SET NULL,
            team_id TEXT REFERENCES teams(id) ON DELETE SET NULL,
            visibility TEXT NOT NULL CHECK (visibility IN ('public','private','organization','team')),
            status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','archived')),
            category TEXT,
            tags_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            archived_at TEXT
        );

        CREATE TABLE IF NOT EXISTS project_members (
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            role TEXT NOT NULL CHECK (role IN ('owner','admin','contributor','viewer')),
            added_by TEXT,
            joined_at TEXT NOT NULL,
            PRIMARY KEY (project_id, user_id)
        );

        CREATE TABLE IF NOT EXISTS artifacts (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            author_id TEXT NOT NULL REFERENCES users(id),
            artifact_type TEXT NOT NULL,
            title TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            metadata_json TEXT NOT NULL DEFAULT '{}',
            current_version INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            deleted_at TEXT,
            deleted_by TEXT
        );

        CREATE TABLE IF NOT EXISTS files (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            filename TEXT NOT NULL,
            content_type TEXT NOT NULL,
            size_bytes INTEGER NOT NULL,
            sha256 TEXT NOT NULL,
            storage_key TEXT NOT NULL,
            uploaded_by TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS artifact_versions (
            id TEXT PRIMARY KEY,
            artifact_id TEXT NOT NULL REFERENCES artifacts(id) ON DELETE CASCADE,
            version INTEGER NOT NULL,
            author_id TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL,
            title TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            content_text TEXT,
            metadata_json TEXT NOT NULL DEFAULT '{}',
            file_id TEXT REFERENCES files(id),
            filename TEXT,
            checksum TEXT,
            size_bytes INTEGER NOT NULL DEFAULT 0,
            change_message TEXT NOT NULL DEFAULT '',
            UNIQUE (artifact_id, version)
        );

        CREATE TABLE IF NOT EXISTS discussions (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            author_id TEXT NOT NULL REFERENCES users(id),
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            deleted_at TEXT
        );

        CREATE TABLE IF NOT EXISTS comments (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            target_type TEXT NOT NULL CHECK (target_type IN ('discussion','artifact','investigation','task')),
            target_id TEXT NOT NULL,
            author_id TEXT NOT NULL REFERENCES users(id),
            parent_id TEXT REFERENCES comments(id) ON DELETE SET NULL,
            body TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            edited_at TEXT,
            deleted_at TEXT
        );

        CREATE TABLE IF NOT EXISTS tasks (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            assignee_id TEXT REFERENCES users(id) ON DELETE SET NULL,
            created_by TEXT NOT NULL REFERENCES users(id),
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open','in_progress','review','done','cancelled')),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            deleted_at TEXT
        );

        CREATE TABLE IF NOT EXISTS reviews (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            target_type TEXT NOT NULL CHECK (target_type IN ('artifact','investigation')),
            target_id TEXT NOT NULL,
            requester_id TEXT NOT NULL REFERENCES users(id),
            reviewer_id TEXT NOT NULL REFERENCES users(id),
            status TEXT NOT NULL DEFAULT 'requested'
                CHECK (status IN ('requested','approved','changes_requested','rejected')),
            note TEXT NOT NULL DEFAULT '',
            decision_comment TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            decided_at TEXT
        );

        CREATE TABLE IF NOT EXISTS notifications (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            project_id TEXT,
            actor_id TEXT,
            kind TEXT NOT NULL,
            message TEXT NOT NULL,
            link TEXT NOT NULL DEFAULT '',
            read_at TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS activity_events (
            id TEXT PRIMARY KEY,
            project_id TEXT,
            org_id TEXT,
            actor_id TEXT,
            action TEXT NOT NULL,
            target_type TEXT NOT NULL DEFAULT '',
            target_id TEXT NOT NULL DEFAULT '',
            summary TEXT NOT NULL DEFAULT '',
            metadata_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS investigations (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            initiator_id TEXT NOT NULL REFERENCES users(id),
            execution_id TEXT NOT NULL,
            domain TEXT NOT NULL,
            config_json TEXT NOT NULL DEFAULT '{}',
            status TEXT NOT NULL DEFAULT 'completed',
            validation_status TEXT NOT NULL DEFAULT 'unvalidated',
            ai_assisted INTEGER NOT NULL DEFAULT 0,
            shared_public INTEGER NOT NULL DEFAULT 0,
            parent_ids_json TEXT NOT NULL DEFAULT '[]',
            result_json TEXT NOT NULL,
            evidence_json TEXT NOT NULL DEFAULT '{}',
            artifact_id TEXT REFERENCES artifacts(id) ON DELETE SET NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """,
    ),
    (
        2,
        "indexes for collaboration lookups",
        """
        CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
        CREATE INDEX IF NOT EXISTS idx_sessions_token ON sessions(token_hash);
        CREATE INDEX IF NOT EXISTS idx_org_members_user ON organization_members(user_id);
        CREATE INDEX IF NOT EXISTS idx_team_members_user ON team_members(user_id);
        CREATE INDEX IF NOT EXISTS idx_invitations_hash ON invitations(token_hash);
        CREATE INDEX IF NOT EXISTS idx_invitations_scope ON invitations(scope_type, scope_id);
        CREATE INDEX IF NOT EXISTS idx_invitations_email ON invitations(email);
        CREATE INDEX IF NOT EXISTS idx_projects_visibility ON projects(visibility, status);
        CREATE INDEX IF NOT EXISTS idx_projects_owner ON projects(owner_id);
        CREATE INDEX IF NOT EXISTS idx_projects_org ON projects(org_id);
        CREATE INDEX IF NOT EXISTS idx_project_members_user ON project_members(user_id);
        CREATE INDEX IF NOT EXISTS idx_artifacts_project ON artifacts(project_id);
        CREATE INDEX IF NOT EXISTS idx_artifact_versions_artifact ON artifact_versions(artifact_id, version);
        CREATE INDEX IF NOT EXISTS idx_comments_target ON comments(target_type, target_id);
        CREATE INDEX IF NOT EXISTS idx_comments_project ON comments(project_id);
        CREATE INDEX IF NOT EXISTS idx_tasks_project ON tasks(project_id);
        CREATE INDEX IF NOT EXISTS idx_reviews_project ON reviews(project_id);
        CREATE INDEX IF NOT EXISTS idx_notifications_user ON notifications(user_id, read_at);
        CREATE INDEX IF NOT EXISTS idx_activity_project ON activity_events(project_id, created_at);
        CREATE INDEX IF NOT EXISTS idx_investigations_project ON investigations(project_id);
        CREATE INDEX IF NOT EXISTS idx_files_project ON files(project_id);
        """,
    ),
    (
        3,
        "phase 4 contributions, forks and reusable knowledge",
        """
        ALTER TABLE projects ADD COLUMN forked_from_project_id TEXT REFERENCES projects(id);
        ALTER TABLE projects ADD COLUMN forked_by TEXT REFERENCES users(id);
        ALTER TABLE projects ADD COLUMN forked_at TEXT;

        CREATE TABLE IF NOT EXISTS contributions (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            target_type TEXT NOT NULL CHECK (target_type IN ('artifact','investigation','project')),
            target_id TEXT NOT NULL,
            author_id TEXT NOT NULL REFERENCES users(id),
            title TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            evidence TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open','changes_requested','approved','rejected','withdrawn')),
            base_version INTEGER,
            proposed_title TEXT,
            proposed_description TEXT,
            proposed_content_text TEXT,
            proposed_metadata_json TEXT NOT NULL DEFAULT '{}',
            proposed_file_id TEXT REFERENCES files(id),
            current_revision INTEGER NOT NULL DEFAULT 1,
            accepted_version INTEGER,
            decided_by TEXT REFERENCES users(id),
            decided_at TEXT,
            decision_comment TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS contribution_revisions (
            id TEXT PRIMARY KEY,
            contribution_id TEXT NOT NULL REFERENCES contributions(id) ON DELETE CASCADE,
            revision_number INTEGER NOT NULL,
            author_id TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL,
            title TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            evidence TEXT NOT NULL DEFAULT '',
            proposed_title TEXT,
            proposed_description TEXT,
            proposed_content_text TEXT,
            proposed_metadata_json TEXT NOT NULL DEFAULT '{}',
            proposed_file_id TEXT REFERENCES files(id),
            base_version INTEGER,
            change_message TEXT NOT NULL DEFAULT '',
            UNIQUE (contribution_id, revision_number)
        );

        CREATE TABLE IF NOT EXISTS knowledge_assets (
            id TEXT PRIMARY KEY,
            source_project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            source_artifact_id TEXT REFERENCES artifacts(id) ON DELETE SET NULL,
            source_investigation_id TEXT REFERENCES investigations(id) ON DELETE SET NULL,
            source_version INTEGER,
            asset_type TEXT NOT NULL CHECK (asset_type IN (
                'validated_experiment','problem_spec','evidence_record','research_finding',
                'reproducible_config','investigation_report','domain_knowledge','other')),
            title TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            content_text TEXT,
            metadata_json TEXT NOT NULL DEFAULT '{}',
            author_id TEXT NOT NULL REFERENCES users(id),
            validation_status TEXT NOT NULL DEFAULT 'human_authored'
                CHECK (validation_status IN (
                'ai_generated','human_authored','experimentally_evaluated','independently_validated')),
            ai_generated INTEGER NOT NULL DEFAULT 0,
            visibility TEXT NOT NULL DEFAULT 'public'
                CHECK (visibility IN ('public','project')),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_contributions_project ON contributions(project_id, status);
        CREATE INDEX IF NOT EXISTS idx_contributions_author ON contributions(author_id);
        CREATE INDEX IF NOT EXISTS idx_contrib_revisions ON contribution_revisions(contribution_id, revision_number);
        CREATE INDEX IF NOT EXISTS idx_knowledge_project ON knowledge_assets(source_project_id);
        CREATE INDEX IF NOT EXISTS idx_knowledge_visibility ON knowledge_assets(visibility, validation_status);
        CREATE INDEX IF NOT EXISTS idx_projects_forked_from ON projects(forked_from_project_id);
        """,
    ),
    (
        4,
        "phase 5 organization research operations",
        """
        CREATE TABLE IF NOT EXISTS research_programmes (
            id TEXT PRIMARY KEY,
            org_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            slug TEXT NOT NULL COLLATE NOCASE,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            discipline TEXT,
            objective TEXT,
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active','paused','completed','archived')),
            owner_id TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (org_id, slug)
        );

        ALTER TABLE projects ADD COLUMN programme_id TEXT REFERENCES research_programmes(id);

        CREATE TABLE IF NOT EXISTS project_relationships (
            id TEXT PRIMARY KEY,
            source_project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            target_project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            relation_type TEXT NOT NULL CHECK (relation_type IN (
                'depends_on','related','prerequisite','extends','conflicts_with','reuses')),
            created_by TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL,
            UNIQUE (source_project_id, target_project_id, relation_type)
        );

        CREATE TABLE IF NOT EXISTS investigation_links (
            id TEXT PRIMARY KEY,
            source_investigation_id TEXT NOT NULL REFERENCES investigations(id) ON DELETE CASCADE,
            target_investigation_id TEXT NOT NULL REFERENCES investigations(id) ON DELETE CASCADE,
            relation_type TEXT NOT NULL CHECK (relation_type IN (
                'related','extends','contradicts','reuses_evidence','shared_hypothesis','depends_on')),
            created_by TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL,
            UNIQUE (source_investigation_id, target_investigation_id, relation_type)
        );

        CREATE TABLE IF NOT EXISTS milestones (
            id TEXT PRIMARY KEY,
            project_id TEXT REFERENCES projects(id) ON DELETE CASCADE,
            org_id TEXT REFERENCES organizations(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open','in_progress','completed','blocked','cancelled')),
            due_date TEXT,
            assignee_id TEXT REFERENCES users(id) ON DELETE SET NULL,
            created_by TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        ALTER TABLE tasks ADD COLUMN milestone_id TEXT REFERENCES milestones(id) ON DELETE SET NULL;

        CREATE TABLE IF NOT EXISTS task_dependencies (
            task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
            depends_on_task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
            created_at TEXT NOT NULL,
            PRIMARY KEY (task_id, depends_on_task_id)
        );

        CREATE INDEX IF NOT EXISTS idx_programmes_org ON research_programmes(org_id);
        CREATE INDEX IF NOT EXISTS idx_project_rels_source ON project_relationships(source_project_id);
        CREATE INDEX IF NOT EXISTS idx_project_rels_target ON project_relationships(target_project_id);
        CREATE INDEX IF NOT EXISTS idx_inv_links_source ON investigation_links(source_investigation_id);
        CREATE INDEX IF NOT EXISTS idx_inv_links_target ON investigation_links(target_investigation_id);
        CREATE INDEX IF NOT EXISTS idx_milestones_project ON milestones(project_id);
        CREATE INDEX IF NOT EXISTS idx_milestones_org ON milestones(org_id);
        CREATE INDEX IF NOT EXISTS idx_tasks_milestone ON tasks(milestone_id);
        """,
    ),
    (
        5,
        "phase 6 autonomous investigation intelligence",
        """
        CREATE TABLE IF NOT EXISTS autonomous_investigations (
            id TEXT PRIMARY KEY,
            project_id TEXT REFERENCES projects(id) ON DELETE CASCADE,
            org_id TEXT REFERENCES organizations(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            problem_statement TEXT NOT NULL,
            domain TEXT NOT NULL DEFAULT 'engineering',
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft','ready','running','paused','awaiting_approval','completed','failed','cancelled')),
            config_json TEXT NOT NULL DEFAULT '{}',
            problem_spec_json TEXT NOT NULL DEFAULT '{}',
            hypotheses_json TEXT NOT NULL DEFAULT '[]',
            gaps_json TEXT NOT NULL DEFAULT '[]',
            plan_json TEXT NOT NULL DEFAULT '[]',
            execution_json TEXT NOT NULL DEFAULT '[]',
            report_json TEXT NOT NULL DEFAULT '{}',
            budget REAL NOT NULL DEFAULT 10,
            max_steps INTEGER NOT NULL DEFAULT 5,
            steps_executed INTEGER NOT NULL DEFAULT 0,
            created_by TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            started_at TEXT,
            completed_at TEXT,
            error TEXT
        );

        CREATE TABLE IF NOT EXISTS autonomous_approvals (
            id TEXT PRIMARY KEY,
            investigation_id TEXT NOT NULL REFERENCES autonomous_investigations(id) ON DELETE CASCADE,
            requested_by TEXT NOT NULL REFERENCES users(id),
            action TEXT NOT NULL,
            risk_level TEXT NOT NULL CHECK (risk_level IN ('safe_analysis','bounded_experiment','approval_required','prohibited')),
            reason TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending','approved','rejected','expired')),
            approver_id TEXT REFERENCES users(id),
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            decided_at TEXT,
            decision_comment TEXT NOT NULL DEFAULT ''
        );

        CREATE INDEX IF NOT EXISTS idx_autonomous_project ON autonomous_investigations(project_id);
        CREATE INDEX IF NOT EXISTS idx_autonomous_org ON autonomous_investigations(org_id);
        CREATE INDEX IF NOT EXISTS idx_autonomous_status ON autonomous_investigations(status);
        CREATE INDEX IF NOT EXISTS idx_autonomous_approvals_inv ON autonomous_approvals(investigation_id);
        """,
    ),
    (
        6,
        "phase 7 knowledge evolution engine",
        """
        ALTER TABLE knowledge_assets ADD COLUMN evolution_status TEXT NOT NULL DEFAULT 'proposed';
        ALTER TABLE knowledge_assets ADD COLUMN confidence REAL;
        ALTER TABLE knowledge_assets ADD COLUMN applicability TEXT NOT NULL DEFAULT '';
        ALTER TABLE knowledge_assets ADD COLUMN limitations TEXT NOT NULL DEFAULT '';
        ALTER TABLE knowledge_assets ADD COLUMN version INTEGER NOT NULL DEFAULT 1;

        CREATE TABLE IF NOT EXISTS knowledge_versions (
            id TEXT PRIMARY KEY,
            knowledge_id TEXT NOT NULL REFERENCES knowledge_assets(id) ON DELETE CASCADE,
            version INTEGER NOT NULL,
            title TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            content_text TEXT,
            metadata_json TEXT NOT NULL DEFAULT '{}',
            validation_status TEXT NOT NULL,
            evolution_status TEXT NOT NULL,
            confidence REAL,
            applicability TEXT NOT NULL DEFAULT '',
            limitations TEXT NOT NULL DEFAULT '',
            changed_by TEXT NOT NULL REFERENCES users(id),
            change_reason TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            UNIQUE (knowledge_id, version)
        );

        CREATE TABLE IF NOT EXISTS knowledge_relationships (
            id TEXT PRIMARY KEY,
            source_knowledge_id TEXT NOT NULL REFERENCES knowledge_assets(id) ON DELETE CASCADE,
            target_knowledge_id TEXT NOT NULL REFERENCES knowledge_assets(id) ON DELETE CASCADE,
            relation_type TEXT NOT NULL CHECK (relation_type IN (
                'supports','contradicts','extends','depends_on','related_to',
                'derived_from','supersedes','applies_to','does_not_apply_to')),
            reason TEXT NOT NULL DEFAULT '',
            provenance TEXT NOT NULL DEFAULT '',
            ai_generated INTEGER NOT NULL DEFAULT 0,
            created_by TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL,
            UNIQUE (source_knowledge_id, target_knowledge_id, relation_type)
        );

        CREATE TABLE IF NOT EXISTS knowledge_validation_events (
            id TEXT PRIMARY KEY,
            knowledge_id TEXT NOT NULL REFERENCES knowledge_assets(id) ON DELETE CASCADE,
            from_status TEXT NOT NULL,
            to_status TEXT NOT NULL,
            actor_id TEXT NOT NULL REFERENCES users(id),
            evidence_refs TEXT NOT NULL DEFAULT '[]',
            comment TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS investigation_knowledge_links (
            id TEXT PRIMARY KEY,
            investigation_id TEXT NOT NULL,
            knowledge_id TEXT NOT NULL REFERENCES knowledge_assets(id) ON DELETE CASCADE,
            influence_type TEXT NOT NULL DEFAULT 'retrieved',
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS knowledge_patterns (
            id TEXT PRIMARY KEY,
            domain TEXT NOT NULL,
            pattern_type TEXT NOT NULL,
            title TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            supporting_investigations TEXT NOT NULL DEFAULT '[]',
            evidence_refs TEXT NOT NULL DEFAULT '[]',
            detection_method TEXT NOT NULL DEFAULT '',
            validation_status TEXT NOT NULL DEFAULT 'proposed',
            created_by TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_knowledge_versions_kid ON knowledge_versions(knowledge_id, version);
        CREATE INDEX IF NOT EXISTS idx_knowledge_rels_source ON knowledge_relationships(source_knowledge_id);
        CREATE INDEX IF NOT EXISTS idx_knowledge_rels_target ON knowledge_relationships(target_knowledge_id);
        CREATE INDEX IF NOT EXISTS idx_knowledge_val_events_kid ON knowledge_validation_events(knowledge_id);
        CREATE INDEX IF NOT EXISTS idx_inv_knowledge_links_inv ON investigation_knowledge_links(investigation_id);
        CREATE INDEX IF NOT EXISTS idx_inv_knowledge_links_kid ON investigation_knowledge_links(knowledge_id);
        CREATE INDEX IF NOT EXISTS idx_knowledge_patterns_domain ON knowledge_patterns(domain);
        """,
    ),
    (
        7,
        "phase 9 production foundation (jobs, audit, metrics)",
        """
        CREATE TABLE IF NOT EXISTS background_jobs (
            id TEXT PRIMARY KEY,
            job_type TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'queued'
                CHECK (status IN ('queued','running','completed','failed','cancelled')),
            payload_json TEXT NOT NULL DEFAULT '{}',
            result_json TEXT NOT NULL DEFAULT '{}',
            error TEXT,
            created_by TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL,
            started_at TEXT,
            completed_at TEXT,
            attempts INTEGER NOT NULL DEFAULT 0,
            max_attempts INTEGER NOT NULL DEFAULT 3,
            progress REAL NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS audit_log (
            id TEXT PRIMARY KEY,
            actor_id TEXT,
            action TEXT NOT NULL,
            target_type TEXT NOT NULL DEFAULT '',
            target_id TEXT NOT NULL DEFAULT '',
            ip TEXT,
            created_at TEXT NOT NULL,
            metadata_json TEXT NOT NULL DEFAULT '{}'
        );

        CREATE INDEX IF NOT EXISTS idx_background_jobs_status ON background_jobs(status, created_at);
        CREATE INDEX IF NOT EXISTS idx_background_jobs_creator ON background_jobs(created_by);
        CREATE INDEX IF NOT EXISTS idx_audit_log_actor ON audit_log(actor_id, created_at);
        """,
    ),
    (
        8,
        "phase 9.1 job reliability and worker safety",
        """
        ALTER TABLE background_jobs ADD COLUMN dedupe_key TEXT;
        ALTER TABLE background_jobs ADD COLUMN timeout_seconds INTEGER NOT NULL DEFAULT 300;
        ALTER TABLE background_jobs ADD COLUMN heartbeat_at TEXT;
        ALTER TABLE background_jobs ADD COLUMN cancelled INTEGER NOT NULL DEFAULT 0;

        CREATE TABLE IF NOT EXISTS background_job_runs (
            id TEXT PRIMARY KEY,
            job_id TEXT NOT NULL REFERENCES background_jobs(id) ON DELETE CASCADE,
            attempt INTEGER NOT NULL,
            status TEXT NOT NULL,
            started_at TEXT NOT NULL,
            completed_at TEXT,
            error TEXT,
            worker_id TEXT
        );

        CREATE INDEX IF NOT EXISTS idx_background_jobs_dedupe ON background_jobs(dedupe_key, status);
        CREATE INDEX IF NOT EXISTS idx_background_job_runs_job ON background_job_runs(job_id, attempt);
        """,
    ),
    (
        9,
        "phase 9.2 background execution reliability",
        """
        ALTER TABLE background_jobs ADD COLUMN worker_id TEXT;
        ALTER TABLE background_jobs ADD COLUMN lease_token TEXT;
        ALTER TABLE background_jobs ADD COLUMN lease_expires_at TEXT;
        ALTER TABLE background_jobs ADD COLUMN cancellation_requested_at TEXT;

        -- Preserve records while removing duplicate active deduplication keys.
        -- Keep the newest active job for each key; mark older active duplicates cancelled.
        UPDATE background_jobs
        SET status = 'cancelled',
            cancelled = 1,
            completed_at = COALESCE(completed_at, datetime('now')),
            error = 'superseded by duplicate dedupe_key during migration 9'
        WHERE dedupe_key IS NOT NULL
          AND status IN ('queued', 'running')
          AND id NOT IN (
              SELECT id FROM (
                  SELECT id,
                         ROW_NUMBER() OVER (
                             PARTITION BY dedupe_key
                             ORDER BY created_at DESC, id DESC
                         ) AS rn
                  FROM background_jobs
                  WHERE dedupe_key IS NOT NULL
                    AND status IN ('queued', 'running')
              )
              WHERE rn = 1
          );

        CREATE UNIQUE INDEX IF NOT EXISTS idx_background_jobs_dedupe_active
            ON background_jobs(dedupe_key)
            WHERE dedupe_key IS NOT NULL
              AND status IN ('queued', 'running');

        CREATE INDEX IF NOT EXISTS idx_background_jobs_lease
            ON background_jobs(status, lease_expires_at);
        """,
    ),
    (
        10,
        "phase 10.2 investigation templates",
        """
        ALTER TABLE investigations ADD COLUMN template_id TEXT;
        ALTER TABLE investigations ADD COLUMN template_version INTEGER;

        CREATE TABLE IF NOT EXISTS investigation_templates (
            id TEXT PRIMARY KEY,
            slug TEXT NOT NULL UNIQUE COLLATE NOCASE,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            domain TEXT,
            owner_id TEXT NOT NULL REFERENCES users(id),
            org_id TEXT REFERENCES organizations(id),
            visibility TEXT NOT NULL CHECK (visibility IN ('private','organization','public')),
            status TEXT NOT NULL CHECK (status IN ('draft','published','deprecated','archived')),
            current_version INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS investigation_template_versions (
            id TEXT PRIMARY KEY,
            template_id TEXT NOT NULL REFERENCES investigation_templates(id) ON DELETE CASCADE,
            version INTEGER NOT NULL,
            problem_definition TEXT NOT NULL DEFAULT '',
            objectives_json TEXT NOT NULL DEFAULT '[]',
            hypotheses_json TEXT NOT NULL DEFAULT '[]',
            evidence_requirements_json TEXT NOT NULL DEFAULT '[]',
            experiments_json TEXT NOT NULL DEFAULT '[]',
            validation_criteria_json TEXT NOT NULL DEFAULT '[]',
            reporting_structure_json TEXT NOT NULL DEFAULT '{}',
            tasks_json TEXT NOT NULL DEFAULT '[]',
            milestones_json TEXT NOT NULL DEFAULT '[]',
            config_json TEXT NOT NULL DEFAULT '{}',
            created_by TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL,
            published_at TEXT,
            is_published INTEGER NOT NULL DEFAULT 0,
            UNIQUE (template_id, version)
        );

        CREATE INDEX IF NOT EXISTS idx_investigation_templates_owner ON investigation_templates(owner_id);
        CREATE INDEX IF NOT EXISTS idx_investigation_templates_org ON investigation_templates(org_id);
        CREATE INDEX IF NOT EXISTS idx_investigation_templates_visibility ON investigation_templates(visibility, status);
        CREATE INDEX IF NOT EXISTS idx_template_versions_template ON investigation_template_versions(template_id, version);
        CREATE INDEX IF NOT EXISTS idx_investigations_template ON investigations(template_id, template_version);
        """,
    ),
    (
        11,
        "phase 10.3 cross-project knowledge reuse and evidence network",
        """
        CREATE TABLE IF NOT EXISTS knowledge_reuse_references (
            id TEXT PRIMARY KEY,
            source_knowledge_id TEXT NOT NULL REFERENCES knowledge_assets(id) ON DELETE CASCADE,
            receiving_project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            receiving_investigation_id TEXT REFERENCES investigations(id) ON DELETE SET NULL,
            note TEXT NOT NULL DEFAULT '',
            created_by TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL,
            UNIQUE (source_knowledge_id, receiving_project_id, receiving_investigation_id)
        );

        CREATE TABLE IF NOT EXISTS entity_relationships (
            id TEXT PRIMARY KEY,
            source_type TEXT NOT NULL,
            source_id TEXT NOT NULL,
            target_type TEXT NOT NULL,
            target_id TEXT NOT NULL,
            relation_type TEXT NOT NULL,
            origin_project_id TEXT REFERENCES projects(id) ON DELETE SET NULL,
            context TEXT NOT NULL DEFAULT '',
            provenance TEXT NOT NULL DEFAULT '',
            validation_state TEXT,
            created_by TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL,
            UNIQUE (source_type, source_id, target_type, target_id, relation_type)
        );

        CREATE INDEX IF NOT EXISTS idx_knowledge_reuse_source ON knowledge_reuse_references(source_knowledge_id);
        CREATE INDEX IF NOT EXISTS idx_knowledge_reuse_project ON knowledge_reuse_references(receiving_project_id);
        CREATE INDEX IF NOT EXISTS idx_entity_rel_source ON entity_relationships(source_type, source_id);
        CREATE INDEX IF NOT EXISTS idx_entity_rel_target ON entity_relationships(target_type, target_id);
        """,
    ),
    (
        12,
        "phase 10.4 knowledge governance and review",
        """
        CREATE TABLE IF NOT EXISTS knowledge_reviews (
            id TEXT PRIMARY KEY,
            knowledge_id TEXT NOT NULL REFERENCES knowledge_assets(id) ON DELETE CASCADE,
            source_knowledge_version INTEGER,
            receiving_project_id TEXT REFERENCES projects(id) ON DELETE SET NULL,
            receiving_investigation_id TEXT REFERENCES investigations(id) ON DELETE SET NULL,
            reviewer_id TEXT NOT NULL REFERENCES users(id),
            review_type TEXT NOT NULL CHECK (review_type IN (
                'clarify','challenge','support','revalidate','reject_recommendation',
                'deprecation_recommendation')),
            status TEXT NOT NULL DEFAULT 'open' CHECK (status IN (
                'open','responded','escalated','resolved','withdrawn')),
            summary TEXT NOT NULL DEFAULT '',
            resolution TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            resolved_at TEXT
        );

        CREATE TABLE IF NOT EXISTS knowledge_review_events (
            id TEXT PRIMARY KEY,
            review_id TEXT NOT NULL REFERENCES knowledge_reviews(id) ON DELETE CASCADE,
            event_type TEXT NOT NULL,
            actor_id TEXT NOT NULL REFERENCES users(id),
            from_status TEXT,
            to_status TEXT,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS knowledge_review_evidence (
            id TEXT PRIMARY KEY,
            review_id TEXT NOT NULL REFERENCES knowledge_reviews(id) ON DELETE CASCADE,
            evidence_type TEXT NOT NULL CHECK (evidence_type IN ('supporting','contradictory')),
            entity_type TEXT NOT NULL,
            entity_id TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_by TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS knowledge_governance_decisions (
            id TEXT PRIMARY KEY,
            review_id TEXT REFERENCES knowledge_reviews(id) ON DELETE SET NULL,
            knowledge_id TEXT NOT NULL REFERENCES knowledge_assets(id) ON DELETE CASCADE,
            knowledge_version INTEGER,
            decision_maker_id TEXT NOT NULL REFERENCES users(id),
            decision_type TEXT NOT NULL,
            previous_status TEXT,
            new_status TEXT,
            rationale TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_knowledge_reviews_knowledge ON knowledge_reviews(knowledge_id);
        CREATE INDEX IF NOT EXISTS idx_knowledge_reviews_reviewer ON knowledge_reviews(reviewer_id);
        CREATE INDEX IF NOT EXISTS idx_knowledge_review_events_review ON knowledge_review_events(review_id);
        CREATE INDEX IF NOT EXISTS idx_knowledge_review_evidence_review ON knowledge_review_evidence(review_id);
        CREATE INDEX IF NOT EXISTS idx_knowledge_gov_decisions_knowledge ON knowledge_governance_decisions(knowledge_id);
        """,
    ),
    (
        13,
        "phase 10.6b federation identity and trust",
        """
        CREATE TABLE IF NOT EXISTS federation_installations (
            id TEXT PRIMARY KEY,
            installation_id TEXT NOT NULL UNIQUE,
            public_key TEXT NOT NULL,
            key_fingerprint TEXT NOT NULL,
            key_version INTEGER NOT NULL DEFAULT 1,
            display_name TEXT NOT NULL DEFAULT '',
            endpoint TEXT NOT NULL DEFAULT '',
            protocol_version TEXT NOT NULL DEFAULT 'chaosmind-federation-trust/1',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS federation_peers (
            id TEXT PRIMARY KEY,
            installation_id TEXT NOT NULL UNIQUE,
            public_key TEXT NOT NULL,
            key_fingerprint TEXT NOT NULL,
            endpoint TEXT NOT NULL DEFAULT '',
            display_label TEXT NOT NULL DEFAULT '',
            approval_state TEXT NOT NULL DEFAULT 'pending'
                CHECK (approval_state IN ('pending','approved','revoked')),
            key_version INTEGER NOT NULL DEFAULT 1,
            registered_by TEXT NOT NULL REFERENCES users(id),
            registered_at TEXT NOT NULL,
            approved_by TEXT REFERENCES users(id),
            approved_at TEXT,
            revoked_by TEXT REFERENCES users(id),
            revoked_at TEXT,
            revocation_reason TEXT NOT NULL DEFAULT '',
            last_verified_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS federation_challenges (
            id TEXT PRIMARY KEY,
            peer_id TEXT REFERENCES federation_peers(id) ON DELETE SET NULL,
            initiator_installation_id TEXT NOT NULL,
            responder_installation_id TEXT NOT NULL,
            nonce TEXT NOT NULL UNIQUE,
            canonical_challenge TEXT NOT NULL,
            challenge_signature TEXT NOT NULL,
            issued_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'issued'
                CHECK (status IN ('issued','responded','verified','rejected','expired')),
            response_signature TEXT,
            responded_at TEXT,
            verified_at TEXT,
            failure_reason TEXT NOT NULL DEFAULT '',
            created_by TEXT REFERENCES users(id),
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS federation_key_history (
            id TEXT PRIMARY KEY,
            installation_id TEXT NOT NULL,
            public_key TEXT NOT NULL,
            key_fingerprint TEXT NOT NULL,
            key_version INTEGER NOT NULL,
            event_type TEXT NOT NULL CHECK (event_type IN ('created','rotated','recovered','revoked')),
            statement TEXT NOT NULL DEFAULT '',
            actor_id TEXT REFERENCES users(id),
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS federation_trust_events (
            id TEXT PRIMARY KEY,
            event_type TEXT NOT NULL,
            actor_id TEXT REFERENCES users(id),
            peer_id TEXT REFERENCES federation_peers(id) ON DELETE SET NULL,
            installation_id TEXT,
            outcome TEXT NOT NULL,
            details_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_federation_peers_state ON federation_peers(approval_state, installation_id);
        CREATE INDEX IF NOT EXISTS idx_federation_challenges_nonce ON federation_challenges(nonce);
        CREATE INDEX IF NOT EXISTS idx_federation_challenges_peer ON federation_challenges(peer_id, status);
        CREATE INDEX IF NOT EXISTS idx_federation_key_history_installation ON federation_key_history(installation_id, key_version);
        CREATE INDEX IF NOT EXISTS idx_federation_trust_events_created ON federation_trust_events(created_at);
        """,
    ),

    (
        14,
        "phase 10.6d federation platform integration",
        """
        CREATE TABLE IF NOT EXISTS federation_administrators (
            user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            granted_by TEXT REFERENCES users(id),
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS federation_import_records (
            id TEXT PRIMARY KEY,
            package_id TEXT NOT NULL UNIQUE,
            exporter_installation_id TEXT NOT NULL,
            source_knowledge_id TEXT,
            source_version TEXT,
            source_validation_status TEXT NOT NULL DEFAULT '',
            package_hash TEXT NOT NULL,
            content_hash TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'received'
                CHECK (status IN ('received','validating','quarantined','ready_for_review','approved','rejected','failed')),
            target_project_id TEXT REFERENCES projects(id) ON DELETE SET NULL,
            local_knowledge_id TEXT REFERENCES knowledge_assets(id) ON DELETE SET NULL,
            inspection_json TEXT NOT NULL DEFAULT '{}',
            warnings_json TEXT NOT NULL DEFAULT '[]',
            errors_json TEXT NOT NULL DEFAULT '[]',
            quarantine_path TEXT NOT NULL DEFAULT '',
            imported_by TEXT NOT NULL REFERENCES users(id),
            imported_at TEXT NOT NULL,
            approved_by TEXT REFERENCES users(id),
            approved_at TEXT,
            rejected_by TEXT REFERENCES users(id),
            rejected_at TEXT,
            rejection_reason TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS federation_import_audit_events (
            id TEXT PRIMARY KEY,
            import_record_id TEXT REFERENCES federation_import_records(id) ON DELETE CASCADE,
            event_type TEXT NOT NULL,
            actor_id TEXT REFERENCES users(id),
            outcome TEXT NOT NULL,
            details_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_federation_imports_status ON federation_import_records(status, imported_at);
        CREATE INDEX IF NOT EXISTS idx_federation_imports_exporter ON federation_import_records(exporter_installation_id);
        CREATE INDEX IF NOT EXISTS idx_federation_import_audit_record ON federation_import_audit_events(import_record_id, created_at);
        """,
    ),

    (
        15,
        "phase 11 problem workflow engine",
        """
        CREATE TABLE IF NOT EXISTS problem_workflows (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            actor_id TEXT NOT NULL,
            domain TEXT,
            problem_name TEXT NOT NULL,
            status TEXT NOT NULL,
            validation_status TEXT NOT NULL,
            config_json TEXT NOT NULL DEFAULT '{}',
            decomposition_json TEXT NOT NULL DEFAULT '{}',
            stages_json TEXT NOT NULL DEFAULT '[]',
            validation_json TEXT NOT NULL DEFAULT '{}',
            reusable_json TEXT NOT NULL DEFAULT '{}',
            result_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """,
    ),

    (
        16,
        "phase 12 problem workflow sharing",
        """
        ALTER TABLE problem_workflows ADD COLUMN visibility TEXT NOT NULL DEFAULT 'project';
        ALTER TABLE problem_workflows ADD COLUMN shared_at TEXT;

        CREATE TABLE IF NOT EXISTS workflow_shares (
            id TEXT PRIMARY KEY,
            workflow_id TEXT NOT NULL REFERENCES problem_workflows(id) ON DELETE CASCADE,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            permission TEXT NOT NULL DEFAULT 'view',
            shared_by TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(workflow_id, user_id)
        );

        CREATE INDEX IF NOT EXISTS idx_workflow_shares_workflow_id ON workflow_shares(workflow_id);
        """,
    ),

    (
        17,
        "phase 12 workspaces",
        """
        CREATE TABLE IF NOT EXISTS workspaces (
            id TEXT PRIMARY KEY,
            organization_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            slug TEXT NOT NULL,
            description TEXT,
            created_by TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            archived_at TEXT,
            UNIQUE(organization_id, slug)
        );

        CREATE TABLE IF NOT EXISTS workspace_projects (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            added_by TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL,
            UNIQUE(workspace_id, project_id)
        );

        CREATE INDEX IF NOT EXISTS idx_workspaces_organization_id ON workspaces(organization_id);
        CREATE INDEX IF NOT EXISTS idx_workspace_projects_workspace_id ON workspace_projects(workspace_id);
        """
    ),

    (
        18,
        "phase 13 investigation model",
        """
        ALTER TABLE investigations ADD COLUMN title TEXT;
        ALTER TABLE investigations ADD COLUMN question TEXT;
        ALTER TABLE investigations ADD COLUMN description TEXT;
        ALTER TABLE investigations ADD COLUMN objectives_json TEXT NOT NULL DEFAULT '[]';
        ALTER TABLE investigations ADD COLUMN lifecycle_state TEXT NOT NULL DEFAULT 'draft';
        ALTER TABLE investigations ADD COLUMN archived_at TEXT;
        UPDATE investigations SET lifecycle_state = 'concluded' WHERE status = 'completed';
        UPDATE investigations SET lifecycle_state = 'active' WHERE status <> 'completed';
        CREATE INDEX IF NOT EXISTS idx_investigations_project_lifecycle ON investigations(project_id, lifecycle_state);
        """
    ),

    (
        19,
        "phase 13 investigation collaboration",
        """
        CREATE TABLE IF NOT EXISTS investigation_members (
            investigation_id TEXT NOT NULL REFERENCES investigations(id) ON DELETE CASCADE,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            role TEXT NOT NULL CHECK (role IN ('admin','contributor','viewer')),
            added_by TEXT NOT NULL REFERENCES users(id),
            joined_at TEXT NOT NULL,
            PRIMARY KEY (investigation_id, user_id)
        );
        CREATE INDEX IF NOT EXISTS idx_investigation_members_user_id ON investigation_members(user_id);

        CREATE TABLE IF NOT EXISTS investigation_decisions (
            id TEXT PRIMARY KEY,
            investigation_id TEXT NOT NULL REFERENCES investigations(id) ON DELETE CASCADE,
            summary TEXT NOT NULL,
            rationale TEXT,
            status TEXT NOT NULL DEFAULT 'recorded',
            decided_by TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_investigation_decisions_investigation_id ON investigation_decisions(investigation_id);
        """
    ),

    (
        20,
        "phase 13 investigation links",
        """
        CREATE TABLE IF NOT EXISTS investigation_refs (
            id TEXT PRIMARY KEY,
            investigation_id TEXT NOT NULL REFERENCES investigations(id) ON DELETE CASCADE,
            target_type TEXT NOT NULL CHECK (target_type IN ('artifact','workflow','knowledge','decision','evidence','hypothesis','experiment','validation','external')),
            target_id TEXT NOT NULL,
            label TEXT,
            note TEXT,
            linked_by TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL,
            UNIQUE (investigation_id, target_type, target_id)
        );
        CREATE INDEX IF NOT EXISTS idx_investigation_refs_investigation_id ON investigation_refs(investigation_id);
        CREATE INDEX IF NOT EXISTS idx_investigation_refs_target ON investigation_refs(target_type, target_id);
        """
    ),

    (
        21,
        "phase 14 investigation lifecycle history",
        """
        INSERT OR IGNORE INTO users (id, username, email, display_name, bio, password_hash, password_salt, password_iterations, is_active, created_at, updated_at) VALUES ('system:migration-21', 'migration-21', 'system@migration-21.invalid', 'Migration 21 system principal', '', '', '', 0, 1, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z');

        CREATE TABLE IF NOT EXISTS investigation_lifecycle_events (
            id TEXT PRIMARY KEY,
            investigation_id TEXT NOT NULL REFERENCES investigations(id) ON DELETE CASCADE,
            from_state TEXT NOT NULL,
            to_state TEXT NOT NULL,
            actor_id TEXT NOT NULL REFERENCES users(id),
            reason TEXT,
            metadata_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_investigation_lifecycle_events_investigation_id ON investigation_lifecycle_events(investigation_id, created_at);

        INSERT INTO investigation_lifecycle_events (id, investigation_id, from_state, to_state, actor_id, reason, metadata_json, created_at)
        SELECT 'lifecycle-backfill-' || id, id, 'draft', lifecycle_state, 'system:migration-21', 'backfilled at migration 21', '{"backfilled": true, "migration": 21}', strftime('%Y-%m-%dT%H:%M:%f', 'now') || '+00:00' FROM investigations;
        """
    ),

    (
        22,
        "phase 14 experiment model and orchestration",
        """
        CREATE TABLE IF NOT EXISTS experiments (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            investigation_id TEXT NOT NULL REFERENCES investigations(id) ON DELETE CASCADE,
            group_id TEXT,
            title TEXT NOT NULL,
            objective TEXT,
            hypothesis_id TEXT,
            strategy TEXT NOT NULL DEFAULT 'manual',
            state TEXT NOT NULL DEFAULT 'draft' CHECK (state IN ('draft','planned','queued','running','completed','failed','cancelled')),
            execution_mode TEXT NOT NULL DEFAULT 'simulated' CHECK (execution_mode IN ('simulated','automated','external')),
            inputs_json TEXT NOT NULL DEFAULT '{}',
            parameters_json TEXT NOT NULL DEFAULT '{}',
            constraints_json TEXT NOT NULL DEFAULT '{}',
            success_criteria_json TEXT NOT NULL DEFAULT '[]',
            metrics_json TEXT NOT NULL DEFAULT '[]',
            config_fingerprint TEXT,
            created_by TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            archived_at TEXT,
            version INTEGER NOT NULL DEFAULT 1
        );
        CREATE INDEX IF NOT EXISTS idx_experiments_project_state ON experiments(project_id, state);
        CREATE INDEX IF NOT EXISTS idx_experiments_investigation_id ON experiments(investigation_id);
        CREATE INDEX IF NOT EXISTS idx_experiments_group_id ON experiments(group_id);

        CREATE TABLE IF NOT EXISTS experiment_dependencies (
            experiment_id TEXT NOT NULL REFERENCES experiments(id) ON DELETE CASCADE,
            depends_on_id TEXT NOT NULL REFERENCES experiments(id) ON DELETE CASCADE,
            created_at TEXT NOT NULL,
            PRIMARY KEY (experiment_id, depends_on_id)
        );

        CREATE TABLE IF NOT EXISTS experiment_state_events (
            id TEXT PRIMARY KEY,
            experiment_id TEXT NOT NULL REFERENCES experiments(id) ON DELETE CASCADE,
            from_state TEXT NOT NULL,
            to_state TEXT NOT NULL,
            actor_id TEXT NOT NULL REFERENCES users(id),
            reason TEXT,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_experiment_state_events_experiment_id ON experiment_state_events(experiment_id, created_at);
        """
    ),

    (
        23,
        "phase 14 experiment execution runs",
        """
        CREATE TABLE IF NOT EXISTS experiment_runs (
            id TEXT PRIMARY KEY,
            experiment_id TEXT NOT NULL REFERENCES experiments(id) ON DELETE CASCADE,
            run_number INTEGER NOT NULL,
            adapter_id TEXT NOT NULL,
            adapter_version TEXT NOT NULL,
            execution_mode TEXT NOT NULL CHECK (execution_mode IN ('simulated','automated')),
            status TEXT NOT NULL CHECK (status IN ('running','completed','failed','timeout','cancelled')),
            started_at TEXT NOT NULL,
            finished_at TEXT,
            duration_ms INTEGER,
            seed INTEGER NOT NULL,
            inputs_json TEXT NOT NULL,
            parameters_json TEXT NOT NULL,
            config_fingerprint TEXT NOT NULL,
            output_json TEXT NOT NULL DEFAULT '{}',
            metrics_json TEXT NOT NULL DEFAULT '{}',
            warnings_json TEXT NOT NULL DEFAULT '[]',
            error_json TEXT,
            parent_run_id TEXT REFERENCES experiment_runs(id),
            created_by TEXT NOT NULL REFERENCES users(id),
            real_world_claim INTEGER NOT NULL DEFAULT 0 CHECK (real_world_claim = 0),
            UNIQUE (experiment_id, run_number)
        );
        CREATE INDEX IF NOT EXISTS idx_experiment_runs_experiment_run ON experiment_runs(experiment_id, run_number);
        CREATE INDEX IF NOT EXISTS idx_experiment_runs_status ON experiment_runs(status);
        """
    ),

    (
        24,
        "phase 14 experiment validations",
        """
        CREATE TABLE IF NOT EXISTS experiment_validations (
            id TEXT PRIMARY KEY,
            experiment_id TEXT NOT NULL REFERENCES experiments(id) ON DELETE CASCADE,
            run_id TEXT NOT NULL REFERENCES experiment_runs(id) ON DELETE CASCADE,
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            kind TEXT NOT NULL CHECK (kind IN ('automated','human_review','independent_verification')),
            overall TEXT NOT NULL CHECK (overall IN ('met','not_met','insufficient_data')),
            criteria_json TEXT NOT NULL,
            notes TEXT,
            validated_by TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_experiment_validations_experiment_id ON experiment_validations(experiment_id);
        CREATE INDEX IF NOT EXISTS idx_experiment_validations_run_id ON experiment_validations(run_id);
        """
    ),

    (
        25,
        "phase 19.2 durable provider infrastructure",
        """
        CREATE TABLE IF NOT EXISTS provider_secret_versions (
            id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL,
            provider_id TEXT NOT NULL,
            secret_name TEXT NOT NULL,
            version INTEGER NOT NULL,
            ciphertext TEXT NOT NULL,
            created_at TEXT NOT NULL,
            created_by TEXT,
            revoked_at TEXT,
            is_active INTEGER NOT NULL DEFAULT 1,
            UNIQUE (tenant_id, provider_id, secret_name, version)
        );
        CREATE INDEX IF NOT EXISTS idx_provider_secret_versions_scope
            ON provider_secret_versions(tenant_id, provider_id, secret_name, is_active);

        CREATE TABLE IF NOT EXISTS provider_usage_ledger (
            id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL,
            provider_id TEXT NOT NULL,
            model_id TEXT NOT NULL,
            request_id TEXT NOT NULL,
            pricing_version INTEGER NOT NULL DEFAULT 1,
            prompt_tokens INTEGER NOT NULL DEFAULT 0,
            completion_tokens INTEGER NOT NULL DEFAULT 0,
            estimated_cost_usd REAL NOT NULL DEFAULT 0,
            actual_cost_usd REAL,
            usage_known INTEGER NOT NULL DEFAULT 1,
            reservation_status TEXT NOT NULL DEFAULT 'reserved'
                CHECK (reservation_status IN ('reserved','reconciled','unknown','released')),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (tenant_id, provider_id, request_id)
        );
        CREATE INDEX IF NOT EXISTS idx_provider_usage_ledger_tenant
            ON provider_usage_ledger(tenant_id, provider_id, created_at);

        CREATE TABLE IF NOT EXISTS provider_unknown_outcomes (
            id TEXT PRIMARY KEY,
            request_id TEXT NOT NULL,
            tenant_id TEXT NOT NULL,
            provider_id TEXT NOT NULL,
            model_id TEXT NOT NULL,
            attempt INTEGER NOT NULL DEFAULT 1,
            last_state TEXT NOT NULL DEFAULT 'unknown',
            estimated_exposure_usd REAL NOT NULL DEFAULT 0,
            estimated_tokens INTEGER NOT NULL DEFAULT 0,
            reconciliation_state TEXT NOT NULL DEFAULT 'unresolved'
                CHECK (reconciliation_state IN ('unresolved','reconciled','dismissed')),
            evidence_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (request_id, attempt)
        );
        CREATE INDEX IF NOT EXISTS idx_provider_unknown_outcomes_state
            ON provider_unknown_outcomes(reconciliation_state, created_at);

        CREATE TABLE IF NOT EXISTS provider_request_traces (
            id TEXT PRIMARY KEY,
            request_id TEXT NOT NULL,
            correlation_id TEXT,
            tenant_id TEXT,
            provider_id TEXT,
            model_id TEXT,
            event TEXT NOT NULL,
            outcome TEXT,
            details_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_provider_request_traces_req
            ON provider_request_traces(request_id, created_at);

        CREATE TABLE IF NOT EXISTS provider_config_versions (
            id TEXT PRIMARY KEY,
            scope TEXT NOT NULL,
            version INTEGER NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE (scope, version)
        );

        CREATE TABLE IF NOT EXISTS provider_pricing_versions (
            id TEXT PRIMARY KEY,
            model_id TEXT NOT NULL,
            version INTEGER NOT NULL,
            input_usd_per_1m REAL NOT NULL,
            output_usd_per_1m REAL NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE (model_id, version)
        );

        CREATE TABLE IF NOT EXISTS provider_budget_policies (
            id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL,
            provider_id TEXT NOT NULL,
            max_cost_usd REAL NOT NULL,
            max_tokens INTEGER NOT NULL,
            version INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE (tenant_id, provider_id, version)
        );

        CREATE TABLE IF NOT EXISTS tenant_quota_leases (
            id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL,
            provider_id TEXT NOT NULL,
            lease_type TEXT NOT NULL,
            lease_key TEXT NOT NULL,
            acquired_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            UNIQUE (tenant_id, provider_id, lease_type, lease_key)
        );
        CREATE INDEX IF NOT EXISTS idx_tenant_quota_leases_expiry
            ON tenant_quota_leases(expires_at);
        """,
    ),

    (
        26,
        "phase 19.2 rate limit windows",
        """
        CREATE TABLE IF NOT EXISTS provider_rate_windows (
            tenant_id TEXT NOT NULL,
            provider_id TEXT NOT NULL,
            window_start TEXT NOT NULL,
            request_count INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (tenant_id, provider_id, window_start)
        );
        """,
    ),
    (
        27,
        "phase 19.4 workflow execution idempotency keys",
        """
        CREATE TABLE IF NOT EXISTS workflow_execution_keys (
            id TEXT PRIMARY KEY,
            scope_id TEXT NOT NULL,
            execution_type TEXT NOT NULL,
            key TEXT NOT NULL,
            request_hash TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            response_json TEXT,
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            UNIQUE (scope_id, execution_type, key)
        );
        """,
    ),    (
        28,
        "phase 19.5.1 workflow execution lifecycle schema",
        """
        CREATE TABLE IF NOT EXISTS workflow_executions (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            workflow_id TEXT,
            actor_id TEXT NOT NULL,
            domain TEXT,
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
        );
        CREATE INDEX IF NOT EXISTS idx_workflow_executions_project_status ON workflow_executions(project_id, status);
        CREATE INDEX IF NOT EXISTS idx_workflow_executions_workflow_id ON workflow_executions(workflow_id);
        """,
    ),

    (
        29,
        "phase 19.5.6 execution operation dispatch",
        """
        ALTER TABLE workflow_executions ADD COLUMN operation TEXT NOT NULL DEFAULT 'workflow.execution';
        """,
    ),

    (
        30,
        "phase 19.5.8 cross-operation workflow steps",
        """
        CREATE TABLE IF NOT EXISTS workflow_execution_steps (
            execution_id TEXT NOT NULL,
            step_name TEXT NOT NULL,
            operation TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('pending','succeeded','failed','skipped')),
            attempt INTEGER NOT NULL DEFAULT 0,
            input_json TEXT NOT NULL DEFAULT '{}',
            output_json TEXT,
            error TEXT,
            started_at TEXT,
            finished_at TEXT,
            PRIMARY KEY (execution_id, step_name)
        );
        CREATE INDEX IF NOT EXISTS idx_workflow_execution_steps_execution
            ON workflow_execution_steps(execution_id);
        """,
    ),

    (
        31,
        "phase 19.5.15 execution lineage",
        """
        ALTER TABLE workflow_executions ADD COLUMN parent_execution_id TEXT NULL;
        CREATE INDEX IF NOT EXISTS idx_workflow_executions_parent
            ON workflow_executions(parent_execution_id);
        """,
    ),

    (
        32,
        "phase 19.5.17 execution key time column types",
        """
        -- Rebuilt in Python by PYTHON_MIGRATIONS[32] so that a bad value can
        -- stop the migration with an error that names the value and the key.
        """,
    ),

    (
        33,
        "phase 19.5.47 programmatic api keys",
        """
        CREATE TABLE IF NOT EXISTS api_keys (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            key_hash TEXT NOT NULL UNIQUE,
            key_prefix TEXT NOT NULL,
            scope TEXT NOT NULL DEFAULT 'read',
            created_at TEXT NOT NULL,
            expires_at TEXT,
            revoked_at TEXT,
            last_used_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_api_keys_user ON api_keys(user_id);
        """,
    ),

    (
        34,
        "phase 19.6 paid plan definition",
        """
        CREATE TABLE IF NOT EXISTS plans (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            description TEXT NOT NULL,
            price_amount REAL NOT NULL CHECK (price_amount > 0),
            currency TEXT NOT NULL CHECK (length(currency) = 3),
            billing_period TEXT NOT NULL CHECK (billing_period IN ('month', 'year')),
            introductory INTEGER NOT NULL DEFAULT 0,
            limits_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        INSERT INTO plans (id, name, description, price_amount, currency,
                           billing_period, introductory, limits_json,
                           created_at, updated_at)
        VALUES ('starter', 'Starter',
                'For independent developers, solo founders and small software teams using AI coding agents.',
                19, 'USD', 'month', 1, '{"max_api_keys": 10, "api_keys": 10, "max_seats": 5, "seats": 5, "max_operations_per_month": 100, "operations_per_month": 100}',
                '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')
        ON CONFLICT(id) DO NOTHING;
        """,
    ),

    (
        35,
        "phase 107 landing leads",
        """
        CREATE TABLE IF NOT EXISTS leads (
            id TEXT PRIMARY KEY,
            email TEXT NOT NULL UNIQUE,
            consent_version TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_leads_created_at
            ON leads(created_at);
        CREATE TABLE IF NOT EXISTS lead_submissions (
            id TEXT PRIMARY KEY,
            email TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_lead_submissions_email_created
            ON lead_submissions(email, created_at);
        """,
    ),


    (
        36,
        "phase 109 test-mode subscriptions",
        """
        CREATE TABLE IF NOT EXISTS organization_subscriptions (
            id TEXT PRIMARY KEY,
            org_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            plan_id TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('test_mode_active', 'cancelled')),
            test_mode INTEGER NOT NULL DEFAULT 1,
            price_amount REAL NOT NULL,
            currency TEXT NOT NULL,
            started_at TEXT NOT NULL,
            cancelled_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_org_subscriptions_org
            ON organization_subscriptions(org_id);
        CREATE INDEX IF NOT EXISTS idx_org_subscriptions_status
            ON organization_subscriptions(status);
        """,
    ),

    (
        37,
        "phase 124 free edition plan",
        """
        CREATE TABLE IF NOT EXISTS plans_new (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            description TEXT NOT NULL,
            price_amount REAL NOT NULL CHECK (price_amount >= 0),
            currency TEXT NOT NULL CHECK (length(currency) = 3),
            billing_period TEXT CHECK (billing_period IS NULL OR billing_period IN ('month', 'year')),
            introductory INTEGER NOT NULL DEFAULT 0,
            limits_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        INSERT INTO plans_new (id, name, description, price_amount, currency,
                               billing_period, introductory, limits_json,
                               created_at, updated_at)
        SELECT id, name, description, price_amount, currency, billing_period,
               introductory, limits_json, created_at, updated_at
        FROM plans;
        DROP TABLE plans;
        ALTER TABLE plans_new RENAME TO plans;
        INSERT INTO plans (id, name, description, price_amount, currency,
                           billing_period, introductory, limits_json,
                           created_at, updated_at)
        VALUES ('free', 'Free',
                'Free edition for one person on one computer. No payment required.',
                0, 'USD', 'month', 0,
                '{"max_api_keys": 5, "api_keys": 5, "max_seats": 5, "seats": 5, "max_operations_per_month": 50, "operations_per_month": 50}',
                '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')
        ON CONFLICT(id) DO NOTHING;
        """,
    ),

]

#: Migrations that need more than plain SQL: version -> callable(connection).
PYTHON_MIGRATIONS: Dict[int, Callable[[Any], None]] = {}


def _key_time_error(column: str, value: Any, row: Any) -> PlatformError:
    return PlatformError(
        "migration 32: workflow_execution_keys.%s value %r of key "
        "(scope_id=%r, execution_type=%r, key=%r) is not a number and not an "
        "ISO 8601 timestamp"
        % (column, value, row["scope_id"], row["execution_type"], row["key"]),
        code="migration_error",
        status=500,
    )


def _key_time_to_real(column: str, value: Any, row: Any) -> Any:
    """Return ``value`` as Unix seconds, or None when it is NULL.

    A number stays that number. A string that is a plain number is parsed. A
    string that is an ISO 8601 timestamp becomes Unix seconds. A timestamp
    without a zone is read as UTC, because the execution key code writes UTC.
    Any other value raises an error that names the value and the row key.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        raise _key_time_error(column, value, row)
    if isinstance(value, (int, float)):
        number = float(value)
        if math.isfinite(number):
            return number
        raise _key_time_error(column, value, row)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            raise _key_time_error(column, value, row)
        try:
            number = float(text)
        except ValueError:
            number = None
        if number is not None:
            if math.isfinite(number):
                return number
            raise _key_time_error(column, value, row)
        candidate = text[:-1] + "+00:00" if text[-1] in ("Z", "z") else text
        try:
            moment = datetime.fromisoformat(candidate)
        except ValueError:
            raise _key_time_error(column, value, row) from None
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        return moment.timestamp()
    raise _key_time_error(column, value, row)


def _migration_32_key_time_types(conn) -> None:
    """Rebuild ``workflow_execution_keys`` with REAL ``created_at``/``expires_at``.

    Migration 27 made both columns TEXT. The code that reads and writes the
    table uses numbers. The rebuild copies every row in one transaction, so a
    failure leaves the database exactly as it was at version 31.
    """
    owns_tx = not conn.in_transaction
    if owns_tx:
        conn.execute("BEGIN IMMEDIATE")
    try:
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' "
            "AND name = 'workflow_execution_keys'"
        ).fetchone():
            # A database that never ran migration 27: the code's own
            # ``_ensure_table`` creates the table with REAL times.
            if owns_tx:
                conn.commit()
            return
        conn.execute(
            "CREATE TABLE workflow_execution_keys_new ("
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
        rows = conn.execute(
            "SELECT id, scope_id, execution_type, key, request_hash, status, "
            "response_json, created_at, expires_at FROM workflow_execution_keys"
        ).fetchall()
        for row in rows:
            created = _key_time_to_real("created_at", row["created_at"], row)
            if created is None:
                raise PlatformError(
                    "migration 32: workflow_execution_keys.created_at is NULL "
                    "of key (scope_id=%r, execution_type=%r, key=%r)"
                    % (row["scope_id"], row["execution_type"], row["key"]),
                    code="migration_error",
                    status=500,
                )
            expires = _key_time_to_real("expires_at", row["expires_at"], row)
            if expires is None:
                raise PlatformError(
                    "migration 32: workflow_execution_keys.expires_at is NULL "
                    "of key (scope_id=%r, execution_type=%r, key=%r)"
                    % (row["scope_id"], row["execution_type"], row["key"]),
                    code="migration_error",
                    status=500,
                )
            conn.execute(
                "INSERT INTO workflow_execution_keys_new (id, scope_id, "
                "execution_type, key, request_hash, status, response_json, "
                "created_at, expires_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (row["id"], row["scope_id"], row["execution_type"], row["key"],
                 row["request_hash"], row["status"], row["response_json"],
                 created, expires),
            )
        conn.execute("DROP TABLE workflow_execution_keys")
        conn.execute(
            "ALTER TABLE workflow_execution_keys_new "
            "RENAME TO workflow_execution_keys"
        )
        if owns_tx:
            conn.commit()
    except BaseException:
        if owns_tx and conn.in_transaction:
            conn.rollback()
        raise


PYTHON_MIGRATIONS[32] = _migration_32_key_time_types