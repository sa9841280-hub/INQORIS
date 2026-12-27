"""Phase 19.5.46 scheduled housekeeping tests (Round 92)."""
from __future__ import annotations

import os
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch

from chaosmind.collab.db import Database
from chaosmind.collab.auth import _ensure_login_lockout_table, _ensure_email_verification_schema
from chaosmind.collab.server import create_server
from chaosmind.collab.housekeeping import run_housekeeping


def _init_db(tmp):
    db_path = os.path.join(tmp, "platform.db")
    db = Database(db_path)
    db.close()
    # ensure login_attempts table
    conn = sqlite3.connect(db_path)
    _ensure_login_lockout_table(conn)
    _ensure_email_verification_schema(conn)
    conn.commit()
    conn.close()
    return db_path


class ScheduledHousekeepingTests(unittest.TestCase):
    def test_01_default_zero_starts_no_task(self):
        with tempfile.TemporaryDirectory(prefix="sh1-", ignore_cleanup_errors=True) as tmp:
            db_path = _init_db(tmp)
            os.environ.pop("CHAOSMIND_HOUSEKEEPING_INTERVAL_SECONDS", None)
            httpd, svc = create_server(db_path=db_path, host="127.0.0.1", port=0,
                                     access_log=False)
            try:
                self.assertIsNone(getattr(httpd, "housekeeping_thread", None))
                self.assertFalse(httpd.api.housekeeping_state["enabled"])
            finally:
                httpd.server_close()
                svc.close()

    def test_02_short_interval_deletes_expired_rows(self):
        with tempfile.TemporaryDirectory(prefix="sh2-", ignore_cleanup_errors=True) as tmp:
            db_path = _init_db(tmp)
            conn = sqlite3.connect(db_path)
            conn.execute(
                "INSERT INTO email_verification_tokens(token_hash, user_id, "
                "created_at, expires_at, used_at) VALUES (?,?,?,?,?)",
                ("h1", "u1", 1000.0, 1000.0, None))
            conn.commit()
            conn.close()

            os.environ["CHAOSMIND_HOUSEKEEPING_INTERVAL_SECONDS"] = "1"
            httpd, svc = create_server(db_path=db_path, host="127.0.0.1", port=0,
                                     access_log=False)
            try:
                time.sleep(2.2)
                conn = sqlite3.connect(db_path)
                n = conn.execute(
                    "SELECT COUNT(*) FROM email_verification_tokens").fetchone()[0]
                conn.close()
                self.assertEqual(n, 0)
                self.assertIsNotNone(httpd.api.housekeeping_state["last_run_at"])
            finally:
                os.environ.pop("CHAOSMIND_HOUSEKEEPING_INTERVAL_SECONDS", None)
                stop = getattr(httpd, "housekeeping_stop", None)
                if stop is not None:
                    stop.set()
                t = getattr(httpd, "housekeeping_thread", None)
                if t is not None:
                    t.join(timeout=5)
                httpd.server_close()
                svc.close()

    def test_03_metrics_reports_enabled_and_last_run(self):
        with tempfile.TemporaryDirectory(prefix="sh3-", ignore_cleanup_errors=True) as tmp:
            db_path = _init_db(tmp)
            os.environ["CHAOSMIND_HOUSEKEEPING_INTERVAL_SECONDS"] = "1"
            httpd, svc = create_server(db_path=db_path, host="127.0.0.1", port=0,
                                     access_log=False)
            try:
                time.sleep(1.8)
                # call metrics handler directly
                status, body = httpd.api._h_metrics(None)
                self.assertEqual(status, 200)
                hk = body["housekeeping"]
                self.assertTrue(hk["enabled"])
                self.assertIsNotNone(hk["last_run_at"])
                self.assertIsInstance(hk["last_deleted_total"], int)
                self.assertIsNone(hk["last_error"])
            finally:
                os.environ.pop("CHAOSMIND_HOUSEKEEPING_INTERVAL_SECONDS", None)
                stop = getattr(httpd, "housekeeping_stop", None)
                if stop is not None:
                    stop.set()
                t = getattr(httpd, "housekeeping_thread", None)
                if t is not None:
                    t.join(timeout=5)
                httpd.server_close()
                svc.close()

    def test_04_failing_run_records_error_and_later_run_happens(self):
        with tempfile.TemporaryDirectory(prefix="sh4-", ignore_cleanup_errors=True) as tmp:
            db_path = _init_db(tmp)
            os.environ["CHAOSMIND_HOUSEKEEPING_INTERVAL_SECONDS"] = "1"
            calls = {"n": 0}

            def flaky(db_path, *a, **k):
                calls["n"] += 1
                if calls["n"] == 1:
                    raise RuntimeError("boom")
                return {"counts": {}, "total": 0, "dry_run": False}

            with patch("chaosmind.collab.housekeeping.run_housekeeping", side_effect=flaky):
                httpd, svc = create_server(db_path=db_path, host="127.0.0.1", port=0,
                                         access_log=False)
                try:
                    time.sleep(1.2)
                    self.assertIsNotNone(httpd.api.housekeeping_state["last_error"])
                    self.assertIn("boom",
                                 httpd.api.housekeeping_state["last_error"] or "")
                    time.sleep(1.5)
                    self.assertGreaterEqual(calls["n"], 2)
                finally:
                    os.environ.pop("CHAOSMIND_HOUSEKEEPING_INTERVAL_SECONDS", None)
                    stop = getattr(httpd, "housekeeping_stop", None)
                    if stop is not None:
                        stop.set()
                    t = getattr(httpd, "housekeeping_thread", None)
                    if t is not None:
                        t.join(timeout=5)
                    httpd.server_close()
                    svc.close()

    def test_05_shutdown_stops_task_without_hang(self):
        with tempfile.TemporaryDirectory(prefix="sh5-", ignore_cleanup_errors=True) as tmp:
            db_path = _init_db(tmp)
            os.environ["CHAOSMIND_HOUSEKEEPING_INTERVAL_SECONDS"] = "1"
            httpd, svc = create_server(db_path=db_path, host="127.0.0.1", port=0,
                                     access_log=False)
            t = httpd.housekeeping_thread
            self.assertIsNotNone(t)
            # simulate serve() finally
            stop = httpd.housekeeping_stop
            stop.set()
            t.join(timeout=5)
            self.assertFalse(t.is_alive())
            os.environ.pop("CHAOSMIND_HOUSEKEEPING_INTERVAL_SECONDS", None)
            httpd.server_close()
            svc.close()

    def test_06_login_attempts_pruned(self):
        with tempfile.TemporaryDirectory(prefix="sh6-", ignore_cleanup_errors=True) as tmp:
            db_path = _init_db(tmp)
            conn = sqlite3.connect(db_path)
            conn.execute(
                "INSERT INTO login_attempts(account_key, failed_count, "
                "locked_until, updated_at) VALUES (?,?,?,?)",
                ("k1", 1, None, 0.0))
            conn.commit()
            conn.close()
            res = run_housekeeping(db_path)
            self.assertIn("login_attempts", res["counts"])
            self.assertEqual(res["counts"]["login_attempts"], 1)
            conn = sqlite3.connect(db_path)
            n = conn.execute(
                "SELECT COUNT(*) FROM login_attempts").fetchone()[0]
            conn.close()
            self.assertEqual(n, 0)


if __name__ == "__main__":
    unittest.main()
