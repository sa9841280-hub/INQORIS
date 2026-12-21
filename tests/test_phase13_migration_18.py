"""Tests for Phase 13 migration 18 (investigation model)."""

import os
import sqlite3
import tempfile
import unittest

from chaosmind.collab.db import Database
from chaosmind.collab.migrations import MIGRATIONS


SCHEMA_MIGRATIONS_DDL = (
    "CREATE TABLE IF NOT EXISTS schema_migrations ("
    "version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)"
)

USER_SQL = (
    "INSERT INTO users (id, username, email, display_name, bio, "
    "password_hash, password_salt, password_iterations, is_active, "
    "created_at, updated_at) VALUES "
    "('user-1', 'u1', 'u1@x', 'User One', '', 'h', 's', 0, 1, "
    "'2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')"
)

PROJECT_SQL = (
    "INSERT INTO projects (id, slug, name, description, owner_id, "
    "org_id, team_id, visibility, status, category, tags_json, "
    "created_at, updated_at, archived_at) VALUES "
    "('proj-1', 'p1', 'P1', 'd', 'user-1', NULL, NULL, 'private', "
    "'active', NULL, '[]', '2026-01-01T00:00:00Z', "
    "'2026-01-01T00:00:00Z', NULL)"
)

INVESTIGATION_SQL = (
    "INSERT INTO investigations (id, project_id, initiator_id, "
    "execution_id, domain, status, result_json, created_at, updated_at) "
    "VALUES (?, 'proj-1', 'user-1', ?, 'engineering', ?, ?, ?, ?)"
)

NEW_COLUMNS = (
    "title", "question", "description", "objectives_json",
    "lifecycle_state", "archived_at",
)


class Phase13Migration18Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _path(self, name):
        return os.path.join(self.tmp.name, name)

    def test_fresh_database_reaches_version_18(self):
        db = Database(self._path("fresh.sqlite"))
        try:
            self.assertEqual(db.schema_version(), 23)
            conn = db.connect()
            versions = [r[0] for r in conn.execute(
                "SELECT version FROM schema_migrations ORDER BY version")]
            self.assertEqual(versions, list(range(1, 24)))
            self.assertEqual(len(versions), len(set(versions)))
            self.assertEqual(
                conn.execute("SELECT MAX(version) FROM schema_migrations")
                .fetchone()[0], 23)
        finally:
            db.close()

    def _build_version_17_database(self, path):
        conn = sqlite3.connect(path)
        try:
            conn.executescript(SCHEMA_MIGRATIONS_DDL)
            conn.commit()
            for version, name, sql in MIGRATIONS:
                if version > 17:
                    break
                conn.executescript(sql)
                conn.execute(
                    "INSERT INTO schema_migrations(version, name, applied_at) "
                    "VALUES (?, ?, datetime('now'))", (version, name))
            conn.commit()
            conn.execute(USER_SQL)
            conn.execute(PROJECT_SQL)
            conn.execute(INVESTIGATION_SQL, (
                "inv-done", "exec-done", "completed",
                '{"final": {}}', "2026-01-01T00:00:00Z",
                "2026-01-01T00:00:00Z"))
            conn.execute(INVESTIGATION_SQL, (
                "inv-run", "exec-run", "running",
                '{"final": {}}', "2026-01-02T00:00:00Z",
                "2026-01-02T00:00:00Z"))
            conn.commit()
            self.assertEqual(
                conn.execute("SELECT MAX(version) FROM schema_migrations")
                .fetchone()[0], 17)
            columns = [r[1] for r in conn.execute(
                "PRAGMA table_info(investigations)")]
            self.assertNotIn("lifecycle_state", columns)
            old_columns = [c for c in columns if c not in NEW_COLUMNS]
            snapshot = {
                row[0]: tuple(row) for row in conn.execute(
                    "SELECT " + ", ".join(old_columns) +
                    " FROM investigations ORDER BY id")
            }
            return old_columns, snapshot
        finally:
            conn.close()

    def test_upgrade_preserves_existing_rows(self):
        path = self._path("upgrade.sqlite")
        old_columns, snapshot = self._build_version_17_database(path)
        self.assertEqual(set(snapshot.keys()), {"inv-done", "inv-run"})
        db = Database(path)
        try:
            self.assertEqual(db.schema_version(), 23)
            conn = db.connect()
            rows = conn.execute(
                "SELECT id, status, lifecycle_state FROM investigations "
                "ORDER BY id").fetchall()
            self.assertEqual(
                [(r["id"], r["status"]) for r in rows],
                [("inv-done", "completed"), ("inv-run", "running")])
            self.assertEqual(rows[0]["lifecycle_state"], "concluded")
            self.assertEqual(rows[1]["lifecycle_state"], "active")
            after = {
                row[0]: tuple(row) for row in conn.execute(
                    "SELECT " + ", ".join(old_columns) +
                    " FROM investigations ORDER BY id")
            }
            self.assertEqual(after, snapshot)
        finally:
            db.close()

    def test_new_columns_accept_values(self):
        db = Database(self._path("columns.sqlite"))
        try:
            self.assertEqual(db.schema_version(), 23)
            with db.transaction() as conn:
                conn.execute(USER_SQL)
                conn.execute(PROJECT_SQL)
                conn.execute(
                    "INSERT INTO investigations (id, project_id, "
                    "initiator_id, execution_id, domain, status, "
                    "result_json, created_at, updated_at, title, question, "
                    "description, objectives_json, lifecycle_state) "
                    "VALUES (?, 'proj-1', 'user-1', ?, 'engineering', "
                    "'running', ?, ?, ?, ?, ?, ?, ?, ?)",
                    ("inv-new", "exec-new", '{"final": {}}',
                     "2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z",
                     "Battery thermal runaway",
                     "Why does cell 3 overheat?",
                     "Investigation into thermal behaviour.",
                     '["measure temperature", "check separator"]',
                     "active"))
            row = db.connect().execute(
                "SELECT * FROM investigations WHERE id = ?",
                ("inv-new",)).fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(row["title"], "Battery thermal runaway")
            self.assertEqual(row["question"], "Why does cell 3 overheat?")
            self.assertEqual(
                row["description"], "Investigation into thermal behaviour.")
            self.assertEqual(
                row["objectives_json"],
                '["measure temperature", "check separator"]')
            self.assertEqual(row["lifecycle_state"], "active")
            self.assertIsNone(row["archived_at"])
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
