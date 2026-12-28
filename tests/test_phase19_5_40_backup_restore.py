"""Phase 19.5.40 backup and restore tests (Round 85)."""
from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import tempfile
import unittest

from chaosmind.cli import cmd_backup, cmd_restore
from chaosmind.collab.db import Database


def _tables(conn):
    return [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' "
        "AND name NOT LIKE 'sqlite_%' ORDER BY name")]


def _counts(conn, tables):
    out = {}
    for table in tables:
        out[table] = conn.execute(
            "SELECT COUNT(*) FROM \"%s\"" % table.replace('"', '""')).fetchone()[0]
    return out


class BackupRestoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(
            prefix="p19-5-40-br-", ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name
        self.storage = os.path.join(self.root, "storage")
        os.makedirs(self.storage, exist_ok=True)
        self.db_path = os.path.join(self.root, "source.db")
        Database(self.db_path).close()

    def _backup(self, out_path, db_path=None, force=False):
        ns = argparse.Namespace(
            out=out_path, db=db_path or self.db_path, force=force)
        return cmd_backup(ns)

    def _restore(self, from_path, db_path, force=False):
        ns = argparse.Namespace(
            from_path=from_path, db=db_path, force=force)
        return cmd_restore(ns)

    def test_01_backup_live_db_matches_tables_and_counts(self):
        out_path = os.path.join(self.root, "backup.db")
        self.assertEqual(self._backup(out_path), 0)
        self.assertTrue(os.path.exists(out_path))
        src = sqlite3.connect(self.db_path)
        dst = sqlite3.connect(out_path)
        try:
            src_tables = _tables(src)
            dst_tables = _tables(dst)
            self.assertEqual(src_tables, dst_tables)
            self.assertEqual(_counts(src, src_tables),
                             _counts(dst, dst_tables))
        finally:
            src.close()
            dst.close()

    def test_02_restore_into_empty_path_accepted_with_schema_32(self):
        backup_path = os.path.join(self.root, "backup.db")
        self.assertEqual(self._backup(backup_path), 0)
        target = os.path.join(self.root, "restored.db")
        self.assertEqual(self._restore(backup_path, target), 0)
        self.assertTrue(os.path.exists(target))
        db = Database(target)
        try:
            self.assertEqual(db.schema_version(), 36)
        finally:
            db.close()

    def test_03_restore_refuses_non_sqlite_file(self):
        bad = os.path.join(self.root, "not_sqlite.txt")
        with open(bad, "w", encoding="utf-8") as handle:
            handle.write("not a database")
        target = os.path.join(self.root, "target.db")
        self.assertEqual(self._restore(bad, target), 1)
        self.assertFalse(os.path.exists(target))

    def test_04_restore_refuses_schema_version_31(self):
        backup_path = os.path.join(self.root, "backup.db")
        self.assertEqual(self._backup(backup_path), 0)
        old = os.path.join(self.root, "oldver.db")
        shutil.copyfile(backup_path, old)
        conn = sqlite3.connect(old)
        try:
            conn.execute("DELETE FROM schema_migrations WHERE version = 36")
            conn.commit()
            self.assertEqual(
                conn.execute(
                    "SELECT COALESCE(MAX(version), 0) FROM schema_migrations"
                ).fetchone()[0], 35)
        finally:
            conn.close()
        target = os.path.join(self.root, "target.db")
        self.assertEqual(self._restore(old, target), 1)
        self.assertFalse(os.path.exists(target))

    def test_05_restore_refuses_existing_target_without_force_and_writes_safety_copy_with_force(self):
        backup_path = os.path.join(self.root, "backup.db")
        self.assertEqual(self._backup(backup_path), 0)
        target = os.path.join(self.root, "target.db")
        Database(target).close()
        self.assertEqual(self._restore(backup_path, target), 1)
        self.assertEqual(self._restore(backup_path, target, force=True), 0)
        safety = [name for name in os.listdir(self.root)
                  if name.startswith("target.db.pre-restore-")]
        self.assertEqual(len(safety), 1)


if __name__ == "__main__":
    unittest.main()
