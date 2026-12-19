"""Tests for Phase 12 database migration integrity."""

import os
import shutil
import sqlite3
import tempfile
import unittest

from chaosmind.collab.db import Database
from chaosmind.collab.migrations import MIGRATIONS


SCHEMA_MIGRATIONS_DDL = (
    "CREATE TABLE IF NOT EXISTS schema_migrations ("
    "version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)"
)


class Phase12MigrationIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_fresh_database_init(self):
        path = os.path.join(self.tmp, "fresh.sqlite")
        db = Database(path)
        try:
            self.assertEqual(db.schema_version(), 17)
            conn = db.connect()
            try:
                row = conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' "
                    "AND name='problem_workflows'").fetchone()
                self.assertIsNotNone(row)
                cols = [r[1] for r in conn.execute(
                    "PRAGMA table_info(problem_workflows)")]
                self.assertIn("visibility", cols)
                self.assertIn("shared_at", cols)
                row = conn.execute(
                    "SELECT COUNT(*) FROM users "
                    "WHERE id='system:federation-transport'").fetchone()
                self.assertEqual(row[0], 1)
                versions = [r[0] for r in conn.execute(
                    "SELECT version FROM schema_migrations ORDER BY version")]
                self.assertEqual(versions, list(range(1, 18)))
            finally:
                conn.close()
        finally:
            db.close()

    def test_upgrade_from_version_14(self):
        path = os.path.join(self.tmp, "upgrade.sqlite")
        conn = sqlite3.connect(path)
        try:
            conn.executescript(SCHEMA_MIGRATIONS_DDL)
            conn.commit()
            for version, name, sql in MIGRATIONS:
                if version > 14:
                    break
                conn.executescript(sql)
                conn.execute(
                    "INSERT INTO schema_migrations(version, name, applied_at) "
                    "VALUES (?, ?, datetime('now'))", (version, name))
            conn.commit()
            conn.execute(
                "INSERT INTO users (id, username, email, display_name, bio, "
                "password_hash, password_salt, password_iterations, is_active, "
                "created_at, updated_at) VALUES "
                "('user-1', 'u1', 'u1@x', 'User One', '', 'h', 's', 0, 1, "
                "'2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')")
            conn.execute(
                "INSERT INTO projects (id, slug, name, description, owner_id, "
                "org_id, team_id, visibility, status, category, tags_json, "
                "created_at, updated_at, archived_at) VALUES "
                "('proj-1', 'p1', 'P1', 'd', 'user-1', NULL, NULL, 'private', "
                "'active', NULL, '[]', '2026-01-01T00:00:00Z', "
                "'2026-01-01T00:00:00Z', NULL)")
            conn.commit()
            self.assertEqual(
                conn.execute("SELECT MAX(version) FROM schema_migrations")
                .fetchone()[0], 14)
            row = conn.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE type='table' "
                "AND name='problem_workflows'").fetchone()
            self.assertEqual(row[0], 0)
        finally:
            conn.close()
        db = Database(path)
        try:
            self.assertEqual(db.schema_version(), 17)
            conn = db.connect()
            try:
                versions = [r[0] for r in conn.execute(
                    "SELECT version FROM schema_migrations ORDER BY version")]
                self.assertEqual(versions, list(range(1, 18)))
                row = conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' "
                    "AND name='problem_workflows'").fetchone()
                self.assertIsNotNone(row)
                cols = [r[1] for r in conn.execute(
                    "PRAGMA table_info(problem_workflows)")]
                self.assertIn("visibility", cols)
                self.assertIn("shared_at", cols)
                row = conn.execute(
                    "SELECT id, slug, name FROM projects WHERE id='proj-1'"
                ).fetchone()
                self.assertIsNotNone(row)
                self.assertEqual(row["id"], "proj-1")
                self.assertEqual(row["slug"], "p1")
                self.assertEqual(row["name"], "P1")
                row = conn.execute(
                    "SELECT id, username FROM users WHERE id='user-1'"
                ).fetchone()
                self.assertIsNotNone(row)
                self.assertEqual(row["id"], "user-1")
                self.assertEqual(row["username"], "u1")
            finally:
                conn.close()
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
