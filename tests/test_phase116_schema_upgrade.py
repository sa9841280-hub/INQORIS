from __future__ import annotations

import os
import tempfile
import unittest

from chaosmind.collab.db import Database
from chaosmind.collab.migrations import MIGRATIONS, PYTHON_MIGRATIONS
from chaosmind.collab.provider_infra import EncryptedSQLiteSecretStore

import chaosmind.collab.db as db_module


class TestPhase116SchemaUpgrade(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(
            prefix="p116-schema-", ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "platform.db")
        self.master_key = None
        from cryptography.fernet import Fernet
        self.master_key = Fernet.generate_key()

    def _snapshot_rows(self, db, table, columns):
        query = "SELECT %s FROM %s ORDER BY 1" % (", ".join(columns), table)
        return [dict(row) for row in db.conn.execute(query).fetchall()]

    def test_schema_changing_upgrade_keeps_data(self):
        db = Database(self.db_path)
        try:
            now = "2026-01-01T00:00:00Z"
            db.conn.execute(
                "INSERT INTO users (id, username, email, display_name, bio, "
                "password_hash, password_salt, password_iterations, is_active, "
                "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                ("u1", "alice", "alice@example.com", "Alice", "", "hash",
                 "salt", 1000, 1, now, now))
            db.conn.execute(
                "INSERT INTO organizations (id, slug, name, description, "
                "owner_id, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
                ("o1", "org-one", "Org One", "", "u1", now, now))
            db.conn.execute(
                "INSERT INTO projects (id, slug, name, description, owner_id, "
                "org_id, visibility, status, tags_json, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                ("p1", "project-one", "Project One", "", "u1", "o1",
                 "private", "active", "[]", now, now))
            db.conn.execute(
                "INSERT INTO workflow_executions (id, project_id, actor_id, "
                "domain, status, request_json, created_at, updated_at, operation) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                ("e1", "p1", "u1", "software_debugging", "succeeded", "{}",
                 now, now, "code.review.static"))
            db.conn.commit()

            store = EncryptedSQLiteSecretStore(db, master_key=self.master_key)
            store.put_secret("tenant-one", "groq", "GROQ_API_KEY",
                             "sealed-secret-value", actor="u1")

            before = {
                "users": self._snapshot_rows(
                    db, "users", ["id", "username", "email"]),
                "organizations": self._snapshot_rows(
                    db, "organizations", ["id", "slug", "name", "owner_id"]),
                "projects": self._snapshot_rows(
                    db, "projects", ["id", "slug", "name", "owner_id"]),
                "workflow_executions": self._snapshot_rows(
                    db, "workflow_executions",
                    ["id", "project_id", "actor_id", "status"]),
                "secret": store.get_secret("tenant-one", "groq", "GROQ_API_KEY"),
                "user_count": db.conn.execute(
                    "SELECT COUNT(*) FROM users").fetchone()[0],
                "organization_count": db.conn.execute(
                    "SELECT COUNT(*) FROM organizations").fetchone()[0],
                "project_count": db.conn.execute(
                    "SELECT COUNT(*) FROM projects").fetchone()[0],
                "execution_count": db.conn.execute(
                    "SELECT COUNT(*) FROM workflow_executions").fetchone()[0],
                "secret_count": db.conn.execute(
                    "SELECT COUNT(*) FROM provider_secret_versions").fetchone()[0],
            }
        finally:
            db.close()

        original_migrations = list(MIGRATIONS)
        original_db_migrations = list(db_module.MIGRATIONS)
        original_python = dict(PYTHON_MIGRATIONS)
        temp_migration = (
            37,
            "round 116 temporary migration",
            "ALTER TABLE organizations ADD COLUMN round116_temp TEXT; "
            "UPDATE organizations SET round116_temp = 'backfilled';",
        )
        try:
            MIGRATIONS.append(temp_migration)

            upgraded = Database(self.db_path)
            try:
                self.assertEqual(upgraded.schema_version(), 37)
                columns = {row["name"] for row in upgraded.conn.execute(
                    "PRAGMA table_info(organizations)").fetchall()}
                self.assertIn("round116_temp", columns)
                org = upgraded.conn.execute(
                    "SELECT round116_temp FROM organizations WHERE id = ?",
                    ("o1",)).fetchone()
                self.assertEqual(org["round116_temp"], "backfilled")

                after = {
                    "users": self._snapshot_rows(
                        upgraded, "users", ["id", "username", "email"]),
                    "organizations": self._snapshot_rows(
                        upgraded, "organizations",
                        ["id", "slug", "name", "owner_id"]),
                    "projects": self._snapshot_rows(
                        upgraded, "projects", ["id", "slug", "name", "owner_id"]),
                    "workflow_executions": self._snapshot_rows(
                        upgraded, "workflow_executions",
                        ["id", "project_id", "actor_id", "status"]),
                    "secret_count": upgraded.conn.execute(
                        "SELECT COUNT(*) FROM provider_secret_versions").fetchone()[0],
                }
                self.assertEqual(before["users"], after["users"])
                self.assertEqual(before["organizations"], after["organizations"])
                self.assertEqual(before["projects"], after["projects"])
                self.assertEqual(
                    before["workflow_executions"], after["workflow_executions"])
                self.assertEqual(
                    before["user_count"],
                    upgraded.conn.execute(
                        "SELECT COUNT(*) FROM users").fetchone()[0])
                self.assertEqual(
                    before["organization_count"],
                    upgraded.conn.execute(
                        "SELECT COUNT(*) FROM organizations").fetchone()[0])
                self.assertEqual(
                    before["project_count"],
                    upgraded.conn.execute(
                        "SELECT COUNT(*) FROM projects").fetchone()[0])
                self.assertEqual(
                    before["execution_count"],
                    upgraded.conn.execute(
                        "SELECT COUNT(*) FROM workflow_executions").fetchone()[0])
                self.assertEqual(before["secret_count"], after["secret_count"])

                upgraded_store = EncryptedSQLiteSecretStore(
                    upgraded, master_key=self.master_key)
                self.assertEqual(
                    upgraded_store.get_secret(
                        "tenant-one", "groq", "GROQ_API_KEY"),
                    "sealed-secret-value")
            finally:
                upgraded.close()
        finally:
            MIGRATIONS[:] = original_migrations
            db_module.MIGRATIONS[:] = original_db_migrations
            PYTHON_MIGRATIONS.clear()
            PYTHON_MIGRATIONS.update(original_python)

        self.assertFalse(any(m[0] == 37 for m in MIGRATIONS))
        self.assertEqual(MIGRATIONS[-1][0], 36)
        self.assertEqual(max(m[0] for m in MIGRATIONS), 36)


if __name__ == "__main__":
    unittest.main()
