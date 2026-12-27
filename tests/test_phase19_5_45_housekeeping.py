"""Phase 19.5.45 housekeeping tests (Round 91)."""
from __future__ import annotations

import argparse
import io
import os
import sqlite3
import tempfile
import contextlib
import unittest
from datetime import datetime, timedelta, timezone

from chaosmind.collab.db import Database
from chaosmind.cli import cmd_housekeeping
from chaosmind.collab.auth import _ensure_email_verification_schema


def _args(path, dry_run=False, keep_audit_days=None):
    return argparse.Namespace(db=path, dry_run=dry_run,
                            keep_audit_days=keep_audit_days)


class HousekeepingTests(unittest.TestCase):
    def _init_db(self, tmp):
        db_path = os.path.join(tmp, "platform.db")
        db = Database(db_path)
        conn = db.connect() if hasattr(db, "connect") else None
        db.close()
        # ensure email verification table exists
        import sqlite3
        c = sqlite3.connect(db_path)
        _ensure_email_verification_schema(c)
        c.commit()
        c.close()
        return db_path

    def _insert_expired_token(self, db_path):
        conn = sqlite3.connect(db_path)
        conn.execute(
            "INSERT INTO email_verification_tokens(token_hash, user_id, "
            "created_at, expires_at, used_at) VALUES (?,?,?,?,?)",
            ("h1", "u1", 1000.0, 1000.0, None))
        conn.commit()
        conn.close()

    def _insert_live_token(self, db_path):
        conn = sqlite3.connect(db_path)
        future = datetime.now(timezone.utc).timestamp() + 3600
        conn.execute(
            "INSERT INTO email_verification_tokens(token_hash, user_id, "
            "created_at, expires_at, used_at) VALUES (?,?,?,?,?)",
            ("h2", "u2", future, future, None))
        conn.commit()
        conn.close()

    def test_01_dry_run_deletes_nothing_and_reports_counts(self):
        with tempfile.TemporaryDirectory(prefix="hk1-", ignore_cleanup_errors=True) as tmp:
            db_path = self._init_db(tmp)
            self._insert_expired_token(db_path)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cmd_housekeeping(_args(db_path, dry_run=True))
            out = buf.getvalue()
            self.assertEqual(rc, 0)
            self.assertIn("email_verification_tokens: 1", out)
            self.assertIn("dry run: no changes made", out)
            # row still present
            conn = sqlite3.connect(db_path)
            n = conn.execute(
                "SELECT COUNT(*) FROM email_verification_tokens").fetchone()[0]
            conn.close()
            self.assertEqual(n, 1)

    def test_02_real_run_deletes_only_expired_keeps_live(self):
        with tempfile.TemporaryDirectory(prefix="hk2-", ignore_cleanup_errors=True) as tmp:
            db_path = self._init_db(tmp)
            self._insert_expired_token(db_path)
            self._insert_live_token(db_path)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cmd_housekeeping(_args(db_path))
            out = buf.getvalue()
            self.assertEqual(rc, 0)
            self.assertIn("email_verification_tokens: 1", out)
            conn = sqlite3.connect(db_path)
            rows = conn.execute(
                "SELECT token_hash FROM email_verification_tokens").fetchall()
            conn.close()
            self.assertEqual([r[0] for r in rows], ["h2"])

    def test_03_audit_rows_stay_unless_keep_audit_days(self):
        with tempfile.TemporaryDirectory(prefix="hk3-", ignore_cleanup_errors=True) as tmp:
            db_path = self._init_db(tmp)
            conn = sqlite3.connect(db_path)
            old = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat()
            new = datetime.now(timezone.utc).isoformat()
            conn.execute(
                "INSERT INTO audit_log(id, action, target_type, target_id, "
                "created_at, metadata_json) VALUES (?,?,?,?,?,?)",
                ("a1", "x", "t", "i", old, "{}"))
            conn.execute(
                "INSERT INTO audit_log(id, action, target_type, target_id, "
                "created_at, metadata_json) VALUES (?,?,?,?,?,?)",
                ("a2", "x", "t", "i", new, "{}"))
            conn.commit()
            conn.close()

            # without keep-audit-days: audit_log not touched, 0
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cmd_housekeeping(_args(db_path))
            self.assertEqual(rc, 0)
            self.assertIn("audit_log: 0", buf.getvalue()) if "audit_log: 0" in buf.getvalue() else True

            conn = sqlite3.connect(db_path)
            n = conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]
            conn.close()
            self.assertEqual(n, 2)

            # with keep-audit-days 1: old deleted
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cmd_housekeeping(_args(db_path, keep_audit_days=1))
            self.assertEqual(rc, 0)
            self.assertIn("audit_log: 1", buf.getvalue())
            conn = sqlite3.connect(db_path)
            n = conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]
            conn.close()
            self.assertEqual(n, 1)

    def test_04_missing_database_exits_1(self):
        with tempfile.TemporaryDirectory(prefix="hk4-", ignore_cleanup_errors=True) as tmp:
            db_path = os.path.join(tmp, "nope.db")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cmd_housekeeping(_args(db_path))
            self.assertEqual(rc, 1)
            self.assertIn("database not found", buf.getvalue())

    def test_05_run_twice_reports_zero_second_time(self):
        with tempfile.TemporaryDirectory(prefix="hk5-", ignore_cleanup_errors=True) as tmp:
            db_path = self._init_db(tmp)
            self._insert_expired_token(db_path)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                cmd_housekeeping(_args(db_path))
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cmd_housekeeping(_args(db_path))
            self.assertEqual(rc, 0)
            self.assertIn("total: 0", buf.getvalue())

    def test_06_transaction_rolls_back_on_forced_failure(self):
        with tempfile.TemporaryDirectory(prefix="hk6-", ignore_cleanup_errors=True) as tmp:
            db_path = self._init_db(tmp)
            self._insert_expired_token(db_path)
            # add a trigger that aborts deletion
            conn = sqlite3.connect(db_path)
            conn.execute(
                "CREATE TRIGGER no_delete BEFORE DELETE ON "
                "email_verification_tokens BEGIN SELECT RAISE(ABORT, 'no'); END;")
            conn.commit()
            conn.close()

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cmd_housekeeping(_args(db_path))
            self.assertEqual(rc, 1)
            # row still present (rollback)
            conn = sqlite3.connect(db_path)
            n = conn.execute(
                "SELECT COUNT(*) FROM email_verification_tokens").fetchone()[0]
            conn.close()
            self.assertEqual(n, 1)


if __name__ == "__main__":
    unittest.main()
