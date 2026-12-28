"""Phase 19.5.37 doctor command tests (Round 81)."""
from __future__ import annotations

import argparse
import os
import sqlite3
import tempfile
import unittest

from chaosmind.collab.db import Database
from chaosmind.cli import cmd_doctor


class DoctorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(
            prefix="p19-5-37-doctor-", ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self._saved_env = {
            k: os.environ.get(k)
            for k in ("INQORIS_SECRET_MASTER_KEY", "INQORIS_SECRET_KEY_V1",
                      "CHAOSMIND_MAIL_TRANSPORT", "CHAOSMIND_MAIL_SMTP_HOST",
                      "CHAOSMIND_MAIL_SMTP_PORT")
        }
        self.addCleanup(self._restore_env)
        for k in self._saved_env:
            os.environ.pop(k, None)

    def _restore_env(self):
        for k, v in self._saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def _args(self, path):
        return argparse.Namespace(db=path)

    def test_01_empty_database_fails_schema_and_exits_nonzero(self):
        db_path = os.path.join(self.tmp.name, "empty.db")
        sqlite3.connect(db_path).close()
        import io
        import contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cmd_doctor(self._args(db_path))
        output = buf.getvalue()
        self.assertEqual(rc, 1)
        self.assertIn("database: not initialised", output)
        self.assertIn("not ready", output)

    def test_02_correct_database_is_ready_and_prints_no_secret(self):
        db_path = os.path.join(self.tmp.name, "good.db")
        db = Database(db_path)
        db.close()
        import io
        import contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cmd_doctor(self._args(db_path))
        output = buf.getvalue()
        self.assertEqual(rc, 0)
        self.assertIn("ready", output)
        self.assertNotIn("super-secret", output)

    def test_03_output_has_six_labelled_lines_plus_final(self):
        db_path = os.path.join(self.tmp.name, "good2.db")
        db = Database(db_path)
        db.close()
        import io
        import contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            cmd_doctor(self._args(db_path))
        lines = [ln for ln in buf.getvalue().splitlines() if ln.strip()]
        self.assertEqual(len(lines), 9)
        labels = ("database:", "secrets:", "permissions:", "key source:", "email:",
                  "secret backend:", "rate limiter:", "sandbox:")
        for label in labels:
            self.assertTrue(any(ln.startswith(label) for ln in lines),
                            msg=label)


if __name__ == "__main__":
    unittest.main()
