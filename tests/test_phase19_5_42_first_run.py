"""Tests for first-run init and doctor behaviour."""

from __future__ import annotations

import argparse
import io
import os
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout

from chaosmind.cli import cmd_doctor, cmd_init
from chaosmind.collab.migrations import MIGRATIONS


class FirstRunTests(unittest.TestCase):
    def _ns(self, **kw):
        return argparse.Namespace(**kw)

    def test_01_doctor_absent_db_reports_not_initialised(self):
        tmp = tempfile.TemporaryDirectory()
        db_path = os.path.join(tmp.name, "missing.db")
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cmd_doctor(self._ns(db=db_path))
        out = buf.getvalue()
        self.assertEqual(rc, 1)
        self.assertIn("database: not initialised", out)
        self.assertIn("inqoris init --db", out)
        self.assertFalse(os.path.exists(db_path))
        tmp.cleanup()

    def test_02_init_then_doctor_ready(self):
        tmp = tempfile.TemporaryDirectory()
        db_path = os.path.join(tmp.name, "platform.db")
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cmd_init(self._ns(db=db_path, force=False))
        self.assertEqual(rc, 0)
        self.assertIn("schema 37", buf.getvalue())
        buf2 = io.StringIO()
        with redirect_stdout(buf2):
            rc2 = cmd_doctor(self._ns(db=db_path))
        self.assertEqual(rc2, 0)
        self.assertIn("ready", buf2.getvalue())
        tmp.cleanup()

    def test_03_doctor_current_db_ready(self):
        tmp = tempfile.TemporaryDirectory()
        db_path = os.path.join(tmp.name, "platform.db")
        cmd_init(self._ns(db=db_path, force=False))
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cmd_doctor(self._ns(db=db_path))
        self.assertEqual(rc, 0)
        self.assertIn("database: ok schema 37/37", buf.getvalue())
        tmp.cleanup()

    def test_04_doctor_behind_schema_not_ready(self):
        tmp = tempfile.TemporaryDirectory()
        db_path = os.path.join(tmp.name, "platform.db")
        cmd_init(self._ns(db=db_path, force=False))
        conn = sqlite3.connect(db_path)
        conn.execute("DELETE FROM schema_migrations WHERE version = 37")
        conn.commit()
        conn.close()
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cmd_doctor(self._ns(db=db_path))
        self.assertEqual(rc, 1)
        self.assertIn("fail schema", buf.getvalue())
        tmp.cleanup()

    def test_05_init_refuses_overwrite_without_force(self):
        tmp = tempfile.TemporaryDirectory()
        db_path = os.path.join(tmp.name, "platform.db")
        cmd_init(self._ns(db=db_path, force=False))
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cmd_init(self._ns(db=db_path, force=False))
        self.assertEqual(rc, 1)
        self.assertIn("already exists", buf.getvalue())
        tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
