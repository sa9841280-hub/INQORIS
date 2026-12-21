"""Tests for Phase 13 migration 20 (investigation refs)."""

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


class Phase13Migration20Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _path(self, name):
        return os.path.join(self.tmp.name, name)

    def test_fresh_database_reaches_version_20(self):
        db = Database(self._path("fresh.sqlite"))
        try:
            self.assertEqual(db.schema_version(), 21)
            conn = db.connect()
            versions = [r[0] for r in conn.execute(
                "SELECT version FROM schema_migrations ORDER BY version")]
            self.assertEqual(versions, list(range(1, 22)))
            self.assertEqual(len(versions), len(set(versions)))
            self.assertEqual(
                conn.execute("SELECT MAX(version) FROM schema_migrations")
                .fetchone()[0], 21)
        finally:
            db.close()

    def _build_version_19_database(self, path):
        conn = sqlite3.connect(path)
        try:
            conn.executescript(SCHEMA_MIGRATIONS_DDL)
            conn.commit()
            for version, name, sql in MIGRATIONS:
                if version > 19:
                    break
                conn.executescript(sql)
                conn.execute(
                    "INSERT INTO schema_migrations(version, name, applied_at) "
                    "VALUES (?, ?, datetime('now'))", (version, name))
            conn.commit()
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
            conn.execute(
                "INSERT INTO investigation_links (id, "
                "source_investigation_id, target_investigation_id, "
                "relation_type, created_by, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                ("old-link-1", "inv-1", "inv-2", "related", "user-1",
                 "2026-01-04T00:00:00Z"))
            conn.commit()
            self.assertEqual(
                conn.execute("SELECT MAX(version) FROM schema_migrations")
                .fetchone()[0], 19)
            tables = {r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertNotIn("investigation_refs", tables)
            rows = {}
            for table, key, value in (
                ("investigations", "id", "inv-1"),
                ("investigation_members", "user_id", "user-2"),
                ("investigation_decisions", "id", "dec-1"),
                ("investigation_links", "id", "old-link-1"),
            ):
                row = conn.execute(
                    "SELECT * FROM %s WHERE %s = ?" % (table, key),
                    (value,)).fetchone()
                columns = [d[0] for d in conn.execute(
                    "SELECT * FROM %s LIMIT 0" % table).description]
                rows[table] = dict(zip(columns, row))
            return rows
        finally:
            conn.close()

    def test_upgrade_from_19_keeps_rows_and_adds_table(self):
        path = self._path("upgrade.sqlite")
        before = self._build_version_19_database(path)
        db = Database(path)
        try:
            self.assertEqual(db.schema_version(), 21)
            conn = db.connect()
            for table, key, value in (
                ("investigations", "id", "inv-1"),
                ("investigation_members", "user_id", "user-2"),
                ("investigation_decisions", "id", "dec-1"),
                ("investigation_links", "id", "old-link-1"),
            ):
                row = conn.execute(
                    "SELECT * FROM %s WHERE %s = ?" % (table, key),
                    (value,)).fetchone()
                self.assertIsNotNone(row)
                after = {c: row[c] for c in before[table]}
                self.assertEqual(after, before[table])
            tables = {r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertIn("investigation_refs", tables)
            columns = [r[1] for r in conn.execute(
                "PRAGMA table_info(investigation_refs)")]
            self.assertEqual(columns, [
                "id", "investigation_id", "target_type", "target_id",
                "label", "note", "linked_by", "created_at"])
            indexes = {r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='index'")}
            self.assertIn("idx_investigation_refs_investigation_id",
                          indexes)
            self.assertIn("idx_investigation_refs_target", indexes)
            old_columns = [r[1] for r in conn.execute(
                "PRAGMA table_info(investigation_links)")]
            self.assertEqual(old_columns, [
                "id", "source_investigation_id", "target_investigation_id",
                "relation_type", "created_by", "created_at"])
        finally:
            db.close()

    def test_ref_rows_constraints_and_cascade(self):
        db = Database(self._path("refs.sqlite"))
        try:
            with db.transaction() as conn:
                conn.execute(USER_SQL)
                conn.execute(PROJECT_SQL)
                conn.execute(INVESTIGATION_SQL, ("inv-1", "exec-1", "{}"))
                conn.execute(
                    "INSERT INTO investigation_refs (id, investigation_id, "
                    "target_type, target_id, label, note, linked_by, "
                    "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    ("ref-1", "inv-1", "artifact", "art-1",
                     "Report artifact", "Auto-generated report", "user-1",
                     "2026-01-04T00:00:00Z"))
                conn.execute(
                    "INSERT INTO investigation_refs (id, investigation_id, "
                    "target_type, target_id, label, note, linked_by, "
                    "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    ("ref-2", "inv-1", "evidence", "ev-1",
                     "Raw evidence", "Sensor log", "user-1",
                     "2026-01-05T00:00:00Z"))
            conn = db.connect()
            rows = [dict(r) for r in conn.execute(
                "SELECT * FROM investigation_refs ORDER BY id")]
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0], {
                "id": "ref-1", "investigation_id": "inv-1",
                "target_type": "artifact", "target_id": "art-1",
                "label": "Report artifact", "note": "Auto-generated report",
                "linked_by": "user-1",
                "created_at": "2026-01-04T00:00:00Z"})
            self.assertEqual(rows[1], {
                "id": "ref-2", "investigation_id": "inv-1",
                "target_type": "evidence", "target_id": "ev-1",
                "label": "Raw evidence", "note": "Sensor log",
                "linked_by": "user-1",
                "created_at": "2026-01-05T00:00:00Z"})
            with self.assertRaises(sqlite3.IntegrityError):
                with db.transaction() as conn:
                    conn.execute(
                        "INSERT INTO investigation_refs (id, "
                        "investigation_id, target_type, target_id, label, "
                        "note, linked_by, created_at) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        ("ref-3", "inv-1", "artifact", "art-1",
                         "Duplicate", None, "user-1",
                         "2026-01-06T00:00:00Z"))
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM investigation_refs"
                ).fetchone()[0], 2)
            with db.transaction() as conn:
                conn.execute(
                    "DELETE FROM investigations WHERE id = 'inv-1'")
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM investigation_refs"
                ).fetchone()[0], 0)
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
