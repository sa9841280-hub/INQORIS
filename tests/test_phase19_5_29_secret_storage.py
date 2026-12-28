"""Phase 19.5.29 local secret storage hardening tests (Round 41).

Uses real SQLite, real background jobs, real HTTP server access logging, and
real redaction helpers. No network calls and no sleeps.

Run:
    CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest tests.test_phase19_5_29_secret_storage -v
"""
from __future__ import annotations

import hashlib
import hmac
import io
import json
import logging
import os
import stat
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

from chaosmind.collab.db import Database, secure_sqlite_path
from chaosmind.collab.errors import ValidationError
from chaosmind.collab.execution_lifecycle import (
    create_execution, record_failure, _ensure_table,
)
from chaosmind.collab.jobs import BackgroundJobManager
from chaosmind.collab.logging_config import JsonFormatter
from chaosmind.collab.operation_workflows import (
    WorkflowStep, _step_request_json, _write_step_row,
)
from chaosmind.collab.security import hash_token
from chaosmind.collab.server import ACCESS_LOGGER, create_server
from chaosmind.collab.service import PlatformService


class _ListHandler(logging.Handler):
    def __init__(self):
        super().__init__()
        self.messages: list[str] = []
        self.logged = threading.Event()

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())
        self.logged.set()


def _insert_actor(db: Database, actor_id: str = "actor1") -> None:
    with db.transaction() as conn:
        conn.execute(
            "INSERT INTO users(id, username, email, display_name, bio, "
            "password_hash, password_salt, password_iterations, is_active, "
            "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (actor_id, actor_id, actor_id + "@example.com", "Actor", "", "h",
             "s", 1, 1, "2020-01-01", "2020-01-01"),
        )


class SecretStorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(
            prefix="p19-5-29-secret-", ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self._saved_env = {
            key: os.environ.get(key)
            for key in ("GROQ_API_KEY", "INQORIS_SECRET_MASTER_KEY",
                        "INQORIS_EXTENSION_TRUSTED_KEYS")
        }
        self.addCleanup(self._restore_env)
        for key in self._saved_env:
            os.environ.pop(key, None)

    def _restore_env(self):
        for key, value in self._saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def test_01_background_job_lease_token_is_stored_as_sha256_hash(self):
        db_path = os.path.join(self.tmp.name, "jobs.db")
        db = Database(db_path)
        self.addCleanup(db.close)
        _insert_actor(db)
        mgr = BackgroundJobManager(db, lambda: 1_700_000_000.0, worker_count=0)
        self.addCleanup(mgr.stop)
        mgr.register("noop", lambda payload, job_id: {"ok": True})
        job = mgr.submit("actor1", "noop", {})

        claimed = mgr._claim_next()
        self.assertIsNotNone(claimed)
        raw_lease = claimed["lease_token"]
        self.assertIsInstance(raw_lease, str)
        with db.transaction() as conn:
            stored = conn.execute(
                "SELECT lease_token, status FROM background_jobs WHERE id = ?",
                (job["id"],),
            ).fetchone()
        self.assertEqual(stored["status"], "running")
        self.assertEqual(stored["lease_token"], hash_token(raw_lease))
        self.assertEqual(
            stored["lease_token"],
            hashlib.sha256(raw_lease.encode("utf-8")).hexdigest(),
        )
        self.assertNotEqual(stored["lease_token"], raw_lease)
        # API serialization never returns the raw token or its stored hash.
        self.assertIsNone(mgr.get(job["id"], "actor1")["lease_token"])

        with db.transaction() as conn:
            self.assertTrue(mgr._lease_matches(conn, job["id"], raw_lease))
            self.assertFalse(mgr._lease_matches(conn, job["id"], "wrong-token"))
        with patch("chaosmind.collab.jobs.hmac.compare_digest",
                   wraps=hmac.compare_digest) as compare:
            with db.transaction() as conn:
                self.assertTrue(mgr._lease_matches(conn, job["id"], raw_lease))
            self.assertGreaterEqual(compare.call_count, 1)

        # A wrong in-memory token cannot complete the job.
        wrong = dict(claimed)
        wrong["lease_token"] = "wrong-token"
        mgr._execute(wrong)
        self.assertEqual(mgr.get(job["id"], "actor1")["status"], "running")
        # The real raw token completes the job and clears the stored hash.
        mgr._execute(claimed)
        final = mgr.get(job["id"], "actor1")
        self.assertEqual(final["status"], "completed")
        self.assertEqual(final["result"], {"ok": True})
        self.assertIsNone(final["lease_token"])
        with db.transaction() as conn:
            row = conn.execute(
                "SELECT lease_token FROM background_jobs WHERE id = ?",
                (job["id"],),
            ).fetchone()
        self.assertIsNone(row["lease_token"])

    def test_02_sqlite_file_and_data_directory_are_owner_only(self):
        calls = []
        real_chmod = os.chmod

        def record(path, mode):
            calls.append((os.path.abspath(str(path)), mode))
            try:
                real_chmod(path, mode)
            except OSError:
                pass

        data_dir = os.path.join(self.tmp.name, "owned_data")
        os.makedirs(data_dir)
        db_path = os.path.join(data_dir, "platform.db")
        with patch("chaosmind.collab.db.os.chmod", side_effect=record):
            db = Database(db_path)
            db.close()
        modes = {path: mode for path, mode in calls}
        if os.name == "posix":
            self.assertEqual(modes.get(os.path.abspath(db_path)), 0o600)
            self.assertEqual(modes.get(os.path.abspath(data_dir)), 0o700)

        # Platforms without usable mode bits are skipped silently.
        with patch("chaosmind.collab.db.os.chmod",
                   side_effect=OSError("mode not supported")):
            db = Database(os.path.join(data_dir, "second.db"))
            db.close()
            secure_sqlite_path(os.path.join(data_dir, "missing.db"))

        if os.name == "posix":
            db = Database(os.path.join(data_dir, "third.db"))
            db.close()
            self.assertEqual(
                stat.S_IMODE(os.stat(os.path.join(data_dir, "third.db")).st_mode),
                0o600,
            )
            self.assertEqual(stat.S_IMODE(os.stat(data_dir).st_mode), 0o700)

    def _start_server(self):
        httpd, svc = create_server(
            db_path=os.path.join(self.tmp.name, "platform.db"),
            storage_dir=os.path.join(self.tmp.name, "uploads"),
            host="127.0.0.1", port=0, access_log=True,
        )
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (httpd.shutdown(), httpd.server_close(),
                                 thread.join(timeout=5), svc.close()))
        return "http://127.0.0.1:%d" % httpd.server_address[1], svc

    def _attach_handler(self, handler):
        old_level = ACCESS_LOGGER.level
        old_propagate = ACCESS_LOGGER.propagate
        ACCESS_LOGGER.setLevel(logging.INFO)
        ACCESS_LOGGER.propagate = False
        ACCESS_LOGGER.addHandler(handler)

        def detach():
            ACCESS_LOGGER.removeHandler(handler)
            ACCESS_LOGGER.setLevel(old_level)
            ACCESS_LOGGER.propagate = old_propagate

        self.addCleanup(detach)

    def _get(self, opener, url, headers=None):
        req = urllib.request.Request(url, headers=headers or {}, method="GET")
        try:
            with opener.open(req, timeout=10) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()

    def test_03_access_log_and_error_response_never_leak_known_key(self):
        known = "known-key-value-4f9a2c7e"
        os.environ["GROQ_API_KEY"] = known
        base, svc = self._start_server()
        handler = _ListHandler()
        self._attach_handler(handler)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

        def boom(*_args, **_kwargs):
            raise RuntimeError("failed with key " + known)

        svc.get_user_profile = boom
        status, body = self._get(
            opener,
            base + "/api/v1/users/alice?token=" + known,
            headers={"Authorization": "Bearer " + known},
        )
        self.assertEqual(status, 500)
        text = body.decode("utf-8")
        self.assertNotIn(known, text)
        self.assertIn("internal error", text)
        self.assertTrue(handler.logged.wait(timeout=2.0))
        self.assertNotIn(known, handler.messages[-1])

        def boom_validation(*_args, **_kwargs):
            raise ValidationError("bad key " + known)

        svc.get_user_profile = boom_validation
        handler.logged.clear()
        status, body = self._get(
            opener, base + "/api/v1/users/alice",
            headers={"Authorization": "Bearer " + known},
        )
        self.assertEqual(status, 400)
        text = body.decode("utf-8")
        self.assertNotIn(known, text)
        self.assertIn("[REDACTED]", text)
        self.assertTrue(handler.logged.wait(timeout=2.0))
        self.assertNotIn(known, handler.messages[-1])

        # Even a formatted exception traceback is redacted.
        try:
            raise RuntimeError("traceback leaked " + known)
        except RuntimeError:
            exc_info = sys.exc_info()
        record = logging.LogRecord(
            "test", logging.ERROR, __file__, 1, "failed " + known, (), exc_info)
        output = JsonFormatter().format(record)
        self.assertNotIn(known, output)
        self.assertIn("[REDACTED]", output)

    def test_04_task_and_job_failure_records_redact_known_key(self):
        known = "known-key-value-4f9a2c7e"
        os.environ["GROQ_API_KEY"] = known
        svc = PlatformService(
            db_path=os.path.join(self.tmp.name, "platform.db"),
            storage_dir=os.path.join(self.tmp.name, "uploads"),
        )
        self.addCleanup(svc.close)
        alice = svc.register("alice", "alice@example.com", "password123")
        project = svc.create_project(alice["user"]["id"], "Quiet Project")
        execution = create_execution(
            svc.db, project_reference=project["id"],
            actor_id=alice["user"]["id"], domain="software_debugging",
            request={"secret": known}, idempotency_key="quiet-key",
        )
        record_failure(svc.db, execution["id"],
                       ValueError("execution failed with " + known))
        row = svc.db.conn.execute(
            "SELECT request_json, error_json FROM workflow_executions WHERE id = ?",
            (execution["id"],),
        ).fetchone()
        self.assertNotIn(known, row["request_json"])
        self.assertNotIn(known, row["error_json"])
        self.assertIn("[REDACTED]", row["error_json"])

        with svc.db.immediate_transaction() as conn:
            _ensure_table(conn)
        step = WorkflowStep("review", "code.review.static", [], lambda r, o: {})
        _write_step_row(
            svc.db, execution["id"], step, status="failed", attempt=1,
            input_json=_step_request_json({"api_key": known, "note": "ok"}),
            output_json=None, error="step failed with " + known,
            started_at="2026-12-26T00:00:00Z",
            finished_at="2026-12-26T00:00:01Z",
        )
        step_row = svc.db.conn.execute(
            "SELECT input_json, error FROM workflow_execution_steps "
            "WHERE execution_id = ?", (execution["id"],),
        ).fetchone()
        self.assertNotIn(known, step_row["input_json"])
        self.assertNotIn(known, step_row["error"])
        self.assertIn("[REDACTED]", step_row["input_json"])
        self.assertIn("[REDACTED]", step_row["error"])

        # A background job handler failure also stores a redacted error.
        _insert_actor(svc.db, "jobactor")
        mgr = BackgroundJobManager(svc.db, lambda: 1_700_000_000.0, worker_count=0)
        self.addCleanup(mgr.stop)
        mgr.register(
            "fail", lambda payload, job_id: (_ for _ in ()).throw(
                ValueError("job failed with " + known)))
        job = mgr.submit("jobactor", "fail", {}, max_attempts=1)
        mgr.process_pending()
        final = mgr.get(job["id"], "jobactor")
        self.assertEqual(final["status"], "failed")
        self.assertIn("job failed with", final["error"])
        self.assertNotIn(known, final["error"])
        self.assertIn("[REDACTED]", final["error"])
        run = svc.db.conn.execute(
            "SELECT error FROM background_job_runs WHERE job_id = ? ORDER BY rowid DESC LIMIT 1",
            (job["id"],),
        ).fetchone()
        self.assertNotIn(known, run["error"])


if __name__ == "__main__":
    unittest.main()
