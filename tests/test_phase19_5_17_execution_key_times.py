"""Phase 19.5.17 migration 32 tests for ``workflow_execution_keys`` time columns.

Real SQLite files, the real migration list and the real idempotency helpers.
No mocks.

Run:
    CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest tests.test_phase19_5_17_execution_key_times -v
"""
from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone

from chaosmind.collab.db import Database
from chaosmind.collab.errors import PlatformError
from chaosmind.collab.migrations import MIGRATIONS, _key_time_to_real
from chaosmind.collab.workflow_execution import (
    _ensure_table,
    complete_execution,
    recover_executions,
    start_execution,
)


def _build_old_database(path: str, max_version: int) -> None:
    """Apply only migrations up to ``max_version`` to a fresh SQLite file."""
    conn = sqlite3.connect(path)
    try:
        conn.execute(
            "CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, "
            "name TEXT NOT NULL, applied_at TEXT NOT NULL)"
        )
        for version, name, sql in MIGRATIONS:
            if version > max_version:
                continue
            conn.executescript(sql)
            conn.execute(
                "INSERT INTO schema_migrations(version, name, applied_at) "
                "VALUES (?, ?, datetime('now'))",
                (version, name),
            )
        conn.commit()
    finally:
        conn.close()


class Migration32KeyTimeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(
            prefix="p19-5-17-mig32-", ignore_cleanup_errors=True
        )
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "platform.db")

    def _column_info(self, path: str) -> dict[str, tuple[str, int, int]]:
        conn = sqlite3.connect(path)
        try:
            rows = conn.execute(
                "PRAGMA table_info(workflow_execution_keys)"
            ).fetchall()
            return {row[1]: (row[2], row[3], row[5]) for row in rows}
        finally:
            conn.close()

    def test_01_fresh_database_reaches_32_with_real_time_columns(self):
        db = Database(self.db_path)
        try:
            self.assertEqual(db.schema_version(), 34)
            self.assertEqual(db.migrate(), [])
        finally:
            db.close()

        cols = self._column_info(self.db_path)
        self.assertEqual(cols["created_at"], ("REAL", 1, 0))
        self.assertEqual(cols["expires_at"], ("REAL", 1, 0))
        self.assertEqual(cols["id"], ("TEXT", 0, 1))

        # Both NOT NULL constraints must reject NULL inserts.
        conn = sqlite3.connect(self.db_path)
        try:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO workflow_execution_keys "
                    "(id, scope_id, execution_type, key, request_hash, status, "
                    "response_json, created_at, expires_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    ("null-exp", "proj-n", "wf", "k-null-exp", "h", "pending",
                     None, 1700000000.0, None),
                )
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO workflow_execution_keys "
                    "(id, scope_id, execution_type, key, request_hash, status, "
                    "response_json, created_at, expires_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    ("null-crt", "proj-n", "wf", "k-null-crt", "h", "pending",
                     None, None, 1700003600.0),
                )
        finally:
            conn.close()

    def test_02_upgrade_from_31_converts_supported_formats(self):
        _build_old_database(self.db_path, 31)
        expected_z = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc).timestamp()
        expected_offset = datetime(2026, 1, 2, 5, 34, 5, tzinfo=timezone.utc).timestamp()
        expected_naive = datetime(2026, 2, 3, 4, 5, 6, tzinfo=timezone.utc).timestamp()

        conn = sqlite3.connect(self.db_path)
        try:
            conn.executemany(
                "INSERT INTO workflow_execution_keys "
                "(id, scope_id, execution_type, key, request_hash, status, "
                "response_json, created_at, expires_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    ("k1", "proj-a", "wf", "num", "h1", "completed", '{"ok":true}',
                     1700000000.25, 1700003600.5),
                    ("k2", "proj-a", "wf", "num-str", "h2", "completed", None,
                     "1700000010", " 1700003610.75 "),
                    ("k3", "proj-b", "wf", "iso-z", "h3", "in_progress", None,
                     "2026-01-02T03:04:05Z", "2026-01-02T11:04:05+05:30"),
                    ("k4", "proj-b", "wf", "iso-naive", "h4", "pending", None,
                     "2026-02-03T04:05:06", "2026-02-03T05:05:06z"),
                ],
            )
            conn.commit()
        finally:
            conn.close()

        db = Database(self.db_path)
        try:
            self.assertEqual(db.schema_version(), 34)
            self.assertEqual(db.migrate(), [])
            rows = {
                r["id"]: r
                for r in db.conn.execute(
                    "SELECT * FROM workflow_execution_keys"
                ).fetchall()
            }
        finally:
            db.close()

        self.assertEqual(len(rows), 4)
        self.assertIsInstance(rows["k1"]["created_at"], float)
        self.assertEqual(rows["k1"]["created_at"], 1700000000.25)
        self.assertEqual(rows["k1"]["expires_at"], 1700003600.5)
        self.assertEqual(rows["k1"]["response_json"], '{"ok":true}')

        self.assertEqual(rows["k2"]["created_at"], 1700000010.0)
        self.assertEqual(rows["k2"]["expires_at"], 1700003610.75)

        self.assertAlmostEqual(rows["k3"]["created_at"], expected_z, places=6)
        self.assertAlmostEqual(rows["k3"]["expires_at"], expected_offset, places=6)

        self.assertAlmostEqual(rows["k4"]["created_at"], expected_naive, places=6)
        self.assertAlmostEqual(rows["k4"]["expires_at"], expected_naive + 3600.0, places=6)

        cols = self._column_info(self.db_path)
        self.assertEqual(cols["created_at"][0], "REAL")
        self.assertEqual(cols["expires_at"][0], "REAL")

    def test_03_bad_time_value_rolls_back_and_names_key_and_value(self):
        cases = [
            ("bad-text", "not-a-timestamp", "1700003600", "created_at"),
            ("bad-nan", "1700000000", "nan", "expires_at"),
            ("bad-empty", "   ", "1700003600", "created_at"),
            ("bad-inf", "1700000000", "inf", "expires_at"),
        ]
        for idx, (key_name, created_at, expires_at, bad_col) in enumerate(cases):
            db_path = os.path.join(self.tmp.name, "bad-%d.db" % idx)
            _build_old_database(db_path, 31)
            conn = sqlite3.connect(db_path)
            try:
                conn.execute(
                    "INSERT INTO workflow_execution_keys "
                    "(id, scope_id, execution_type, key, request_hash, status, "
                    "response_json, created_at, expires_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    ("id-1", "scope-x", "exec-y", key_name, "h1", "pending",
                     None, created_at, expires_at),
                )
                conn.commit()
            finally:
                conn.close()

            with self.assertRaises(PlatformError) as ctx:
                Database(db_path)
            msg = str(ctx.exception)
            self.assertIn("migration 32", msg)
            self.assertIn("workflow_execution_keys.%s" % bad_col, msg)
            self.assertIn("scope-x", msg)
            self.assertIn("exec-y", msg)
            self.assertIn(key_name, msg)

            # Database must remain completely at version 31 with TEXT columns.
            conn = sqlite3.connect(db_path)
            try:
                ver = conn.execute(
                    "SELECT MAX(version) FROM schema_migrations"
                ).fetchone()[0]
                self.assertEqual(ver, 31)
                tables = {
                    r[0]
                    for r in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type = 'table'"
                    ).fetchall()
                }
                self.assertNotIn("workflow_execution_keys_new", tables)
                row = conn.execute(
                    "SELECT created_at, expires_at FROM workflow_execution_keys "
                    "WHERE key = ?",
                    (key_name,),
                ).fetchone()
                self.assertEqual(row, (created_at, expires_at))
            finally:
                conn.close()
            cols = self._column_info(db_path)
            self.assertEqual(cols["created_at"][0], "TEXT")
            self.assertEqual(cols["expires_at"][0], "TEXT")

    def test_04_missing_table_at_31_and_bool_rejected(self):
        # Bool is rejected even though bool is a subclass of int.
        row = {"scope_id": "s1", "execution_type": "t1", "key": "k-bool"}
        with self.assertRaises(PlatformError) as ctx:
            _key_time_to_real("created_at", True, row)
        self.assertIn("k-bool", str(ctx.exception))
        self.assertIn("True", str(ctx.exception))

        # A database at version 31 without workflow_execution_keys migrates cleanly.
        _build_old_database(self.db_path, 31)
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute("DROP TABLE workflow_execution_keys")
            conn.commit()
        finally:
            conn.close()
        db = Database(self.db_path)
        try:
            self.assertEqual(db.schema_version(), 34)
            self.assertEqual(db.migrate(), [])
        finally:
            db.close()

    def test_05_runtime_helpers_work_after_migration_32(self):
        db = Database(self.db_path)
        self.addCleanup(db.close)
        status, _ = start_execution(
            db,
            scope_id="proj-rt",
            execution_type="workflow",
            idempotency_key="key-rt-1",
            request_data={"seed": 7},
            ttl_seconds=60,
        )
        self.assertEqual(status, "new")
        complete_execution(
            db,
            scope_id="proj-rt",
            execution_type="workflow",
            idempotency_key="key-rt-1",
            response={"ok": True},
        )
        replay_status, replay_payload = start_execution(
            db,
            scope_id="proj-rt",
            execution_type="workflow",
            idempotency_key="key-rt-1",
            request_data={"seed": 7},
            ttl_seconds=60,
        )
        self.assertEqual(replay_status, "replay")
        self.assertEqual(replay_payload, '{"ok": true}')

        status2, _ = start_execution(
            db,
            scope_id="proj-rt",
            execution_type="workflow",
            idempotency_key="key-rt-2",
            request_data={"seed": 8},
            ttl_seconds=60,
        )
        self.assertEqual(status2, "new")
        self.assertEqual(recover_executions(db, timeout_seconds=0), 1)

    def test_06_live_table_and_ensure_table_match_migration_32(self):
        expected_columns = [
            (0, "id", "TEXT", 0, None, 1),
            (1, "scope_id", "TEXT", 1, None, 0),
            (2, "execution_type", "TEXT", 1, None, 0),
            (3, "key", "TEXT", 1, None, 0),
            (4, "request_hash", "TEXT", 1, None, 0),
            (5, "status", "TEXT", 1, "'pending'", 0),
            (6, "response_json", "TEXT", 0, None, 0),
            (7, "created_at", "REAL", 1, None, 0),
            (8, "expires_at", "REAL", 1, None, 0),
        ]

        def _unique_column_sets(conn: sqlite3.Connection) -> set[tuple[str, ...]]:
            uniques: set[tuple[str, ...]] = set()
            for idx in conn.execute("PRAGMA index_list(workflow_execution_keys)"):
                if idx[2]:  # unique
                    cols = tuple(
                        row[2]
                        for row in conn.execute(
                            'PRAGMA index_info("%s")' % idx[1].replace('"', '""')
                        )
                    )
                    uniques.add(cols)
            return uniques

        db = Database(self.db_path)
        try:
            self.assertEqual(db.schema_version(), 34)
            live_cols = list(
                db.conn.execute("PRAGMA table_info(workflow_execution_keys)").fetchall()
            )
            live_tuples = [tuple(row) for row in live_cols]
            live_pk = [row[1] for row in live_tuples if row[5]]
            live_uniques = _unique_column_sets(db.conn)
        finally:
            db.close()

        self.assertEqual(live_tuples, expected_columns)
        self.assertEqual(live_pk, ["id"])
        self.assertIn(("scope_id", "execution_type", "key"), live_uniques)

        raw_path = os.path.join(self.tmp.name, "ensure_only.db")
        raw = sqlite3.connect(raw_path)
        try:
            _ensure_table(raw)
            ensure_tuples = [
                tuple(row)
                for row in raw.execute("PRAGMA table_info(workflow_execution_keys)")
            ]
            ensure_pk = [row[1] for row in ensure_tuples if row[5]]
            ensure_uniques = _unique_column_sets(raw)
        finally:
            raw.close()

        self.assertEqual(ensure_tuples, live_tuples)
        self.assertEqual(ensure_pk, ["id"])
        self.assertEqual(ensure_uniques, live_uniques)


if __name__ == "__main__":
    unittest.main()
