"""Tests for Phase 13 migration 19 (investigation collaboration)."""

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

USER2_SQL = (
    "INSERT INTO users (id, username, email, display_name, bio, "
    "password_hash, password_salt, password_iterations, is_active, "
    "created_at, updated_at) VALUES "
    "('user-2', 'u2', 'u2@x', 'User Two', '', 'h', 's', 0, 1, "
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
    "execution_id, domain, status, result_json, created_at, updated_at, "
    "title, question, description, objectives_json, lifecycle_state) "
    "VALUES (?, 'proj-1', 'user-1', ?, 'engineering', 'running', "
    "?, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z', "
    "'Thermal study', 'Why does cell 3 overheat?', NULL, '[]', 'active')"
)


class Phase13Migration19Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _path(self, name):
        return os.path.join(self.tmp.name, name)

    def test_fresh_database_reaches_version_19(self):
        db = Database(self._path("fresh.sqlite"))
        try:
            self.assertEqual(db.schema_version(), 20)
            conn = db.connect()
            versions = [r[0] for r in conn.execute(
                "SELECT version FROM schema_migrations ORDER BY version")]
            self.assertEqual(versions, list(range(1, 21)))
            self.assertEqual(len(versions), len(set(versions)))
            self.assertEqual(
                conn.execute("SELECT MAX(version) FROM schema_migrations")
                .fetchone()[0], 20)
        finally:
            db.close()

    def _build_version_18_database(self, path):
        conn = sqlite3.connect(path)
        try:
            conn.executescript(SCHEMA_MIGRATIONS_DDL)
            conn.commit()
            for version, name, sql in MIGRATIONS:
                if version > 18:
                    break
                conn.executescript(sql)
                conn.execute(
                    "INSERT INTO schema_migrations(version, name, applied_at) "
                    "VALUES (?, ?, datetime('now'))", (version, name))
            conn.commit()
            conn.execute(USER_SQL)
            conn.execute(PROJECT_SQL)
            conn.execute(INVESTIGATION_SQL, ("inv-1", "exec-1", "{}"))
            conn.commit()
            self.assertEqual(
                conn.execute("SELECT MAX(version) FROM schema_migrations")
                .fetchone()[0], 18)
            tables = {r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertNotIn("investigation_members", tables)
            self.assertNotIn("investigation_decisions", tables)
            row = conn.execute(
                "SELECT * FROM investigations WHERE id = 'inv-1'").fetchone()
            columns = [d[0] for d in conn.execute(
                "SELECT * FROM investigations LIMIT 0").description]
            return columns, dict(zip(columns, row))
        finally:
            conn.close()

    def test_upgrade_from_18_keeps_rows(self):
        path = self._path("upgrade.sqlite")
        columns, before = self._build_version_18_database(path)
        db = Database(path)
        try:
            self.assertEqual(db.schema_version(), 20)
            conn = db.connect()
            row = conn.execute(
                "SELECT * FROM investigations WHERE id = 'inv-1'").fetchone()
            self.assertIsNotNone(row)
            after = {c: row[c] for c in columns}
            self.assertEqual(after, before)
            tables = {r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertIn("investigation_members", tables)
            self.assertIn("investigation_decisions", tables)
            indexes = {r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='index'")}
            self.assertIn("idx_investigation_members_user_id", indexes)
            self.assertIn("idx_investigation_decisions_investigation_id",
                          indexes)
        finally:
            db.close()

    def test_member_and_decision_rows(self):
        db = Database(self._path("collab.sqlite"))
        try:
            with db.transaction() as conn:
                conn.execute(USER_SQL)
                conn.execute(USER2_SQL)
                conn.execute(PROJECT_SQL)
                conn.execute(INVESTIGATION_SQL, ("inv-1", "exec-1", "{}"))
                conn.execute(
                    "INSERT INTO investigation_members (investigation_id, "
                    "user_id, role, added_by, joined_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    ("inv-1", "user-2", "contributor", "user-1",
                     "2026-01-02T00:00:00Z"))
                conn.execute(
                    "INSERT INTO investigation_decisions (id, "
                    "investigation_id, summary, rationale, status, "
                    "decided_by, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    ("dec-1", "inv-1", "Keep the draft objective",
                     "Measured data supports it", "recorded", "user-1",
                     "2026-01-03T00:00:00Z", "2026-01-03T00:00:00Z"))
            conn = db.connect()
            member = conn.execute(
                "SELECT * FROM investigation_members "
                "WHERE investigation_id = 'inv-1'").fetchone()
            self.assertIsNotNone(member)
            self.assertEqual(member["user_id"], "user-2")
            self.assertEqual(member["role"], "contributor")
            self.assertEqual(member["added_by"], "user-1")
            self.assertEqual(member["joined_at"], "2026-01-02T00:00:00Z")
            decision = conn.execute(
                "SELECT * FROM investigation_decisions "
                "WHERE id = 'dec-1'").fetchone()
            self.assertIsNotNone(decision)
            self.assertEqual(decision["investigation_id"], "inv-1")
            self.assertEqual(decision["summary"], "Keep the draft objective")
            self.assertEqual(decision["rationale"],
                             "Measured data supports it")
            self.assertEqual(decision["status"], "recorded")
            self.assertEqual(decision["decided_by"], "user-1")
            with db.transaction() as conn:
                conn.execute(
                    "DELETE FROM investigations WHERE id = 'inv-1'")
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM investigation_members").fetchone()[0],
                0)
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM investigation_decisions"
                ).fetchone()[0], 0)
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
