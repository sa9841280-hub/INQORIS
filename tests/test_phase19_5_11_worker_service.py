"""Phase 19.5.11 supervised worker service tests.

Each test runs the real CLI in a real subprocess against a real SQLite file and
a real temporary state directory. No mocks.

Run:
    CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest tests.test_phase19_5_11_worker_service -v
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request

from chaosmind.collab.db import Database
from chaosmind.collab.server import create_server


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(REPO_ROOT, "src")


class WorkerServiceTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(
            prefix="p19-5-11-", ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.state_dir = os.path.join(self.tmp.name, "state")
        self.db_path = os.path.join(self.tmp.name, "platform.db")
        self.env = os.environ.copy()
        existing = self.env.get("PYTHONPATH", "")
        parts = [p for p in existing.split(os.pathsep) if p]
        if SRC_DIR not in parts:
            parts.insert(0, SRC_DIR)
        self.env["PYTHONPATH"] = os.pathsep.join(parts)
        self.env["CHAOSMIND_WORKER_STATE"] = self.state_dir
        self.env["CHAOSMIND_DB_PATH"] = self.db_path
        self.env["CHAOSMIND_WORKER_STALE_SECONDS"] = "1"
        self.env["CHAOSMIND_WORKER_POLL_INTERVAL"] = "0.2"
        self.addCleanup(self._force_cleanup)

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------
    def _cli(self, *args, timeout=120):
        return subprocess.run(
            [sys.executable, "-m", "chaosmind.cli", "worker"] + list(args),
            cwd=REPO_ROOT, env=self.env, capture_output=True, text=True,
            timeout=timeout)

    def _start(self, *extra):
        return self._cli("start", "--threads", "1", "--interval", "0.2", *extra)

    def _stop(self):
        return self._cli("stop")

    def _status(self):
        return self._cli("status")

    def _state(self):
        try:
            with open(os.path.join(self.state_dir, "worker.json"),
                      "r", encoding="utf-8") as handle:
                return json.load(handle)
        except (OSError, ValueError):
            return {}

    def _log_text(self):
        try:
            with open(os.path.join(self.state_dir, "worker.log"),
                      "r", encoding="utf-8") as handle:
                return handle.read()
        except OSError:
            return ""

    def _wait_for(self, predicate, label, timeout=45.0):
        deadline = time.time() + timeout
        last = None
        while time.time() < deadline:
            try:
                last = predicate()
            except Exception as exc:  # noqa: BLE001
                last = exc
            if last:
                return last
            time.sleep(0.2)
        self.fail("timed out waiting for %s; last value: %r; log:\n%s"
                  % (label, last, self._log_text()))

    def _kill_pid(self, pid):
        pid = int(pid)
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/PID", str(pid)],
                           capture_output=True, check=False)
        else:
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass

    def _force_cleanup(self):
        try:
            self._stop()
        except Exception:
            pass
        state = self._state()
        for key in ("child_pid", "supervisor_pid"):
            pid = state.get(key)
            if pid:
                try:
                    self._kill_pid(pid)
                except Exception:
                    pass

    # ------------------------------------------------------------------
    # database seeding
    # ------------------------------------------------------------------
    def _seed_execution(self):
        """Create a real project and execution through the real HTTP server."""
        httpd, svc = create_server(
            db_path=self.db_path,
            storage_dir=os.path.join(self.tmp.name, "uploads"),
            host="127.0.0.1", port=0)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        base = "http://127.0.0.1:%d" % httpd.server_address[1]
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

        def call(method, path, body=None, token=None):
            data = json.dumps(body).encode("utf-8") if body is not None else None
            req = urllib.request.Request(base + path, data=data, method=method)
            req.add_header("Content-Type", "application/json")
            if token:
                req.add_header("Authorization", "Bearer " + token)
            with opener.open(req) as resp:
                return json.loads(resp.read().decode("utf-8"))

        try:
            reg = call("POST", "/api/auth/register", {
                "username": "svc", "email": "svc@example.com",
                "password": "password123"})
            project = call("POST", "/api/projects", {
                "name": "Service Project", "visibility": "private"},
                reg["token"])
            created = call(
                "POST", "/api/projects/%s/executions" % project["id"],
                {"domain": "software_debugging", "request": {"seed": 3},
                 "idempotency_key": "svc-row", "max_attempts": 3},
                reg["token"])
            return created["id"]
        finally:
            try:
                httpd.shutdown()
            except Exception:
                pass
            try:
                httpd.server_close()
            except Exception:
                pass
            thread.join(timeout=5)
            try:
                svc.close()
            except Exception:
                pass

    def _mark_stale_running(self, execution_id):
        db = Database(self.db_path)
        try:
            with db.immediate_transaction() as conn:
                conn.execute(
                    "UPDATE workflow_executions SET status = 'running', "
                    "started_at = '2020-01-01T00:00:00Z', "
                    "heartbeat_at = '2020-01-01T00:00:00Z' WHERE id = ?",
                    (execution_id,))
                conn.commit()
            with db.transaction() as conn:
                row = conn.execute(
                    "SELECT status FROM workflow_executions WHERE id = ?",
                    (execution_id,)).fetchone()
            self.assertEqual(row["status"], "running")
        finally:
            db.close()

    def _row(self, execution_id):
        db = Database(self.db_path)
        try:
            with db.transaction() as conn:
                row = conn.execute(
                    "SELECT status, error_json FROM workflow_executions "
                    "WHERE id = ?", (execution_id,)).fetchone()
            return dict(row) if row is not None else {}
        finally:
            db.close()


class ServiceLifecycleTests(WorkerServiceTestBase):
    def test_01_start_status_running_then_stop_then_status_stopped(self):
        started = self._start()
        self.assertEqual(started.returncode, 0, started.stderr)
        self.assertIn("worker started", started.stdout)
        self.assertIn("state dir:", started.stdout)
        self.assertIn("log:", started.stdout)

        state = self._wait_for(
            lambda: self._state() if self._state().get("child_pid") else None,
            "supervisor child pid")
        self.assertTrue(state.get("supervisor_pid"))

        status = self._status()
        self.assertEqual(status.returncode, 0, status.stdout + status.stderr)
        self.assertIn("status: running", status.stdout)
        self.assertIn("pid: %s" % state["supervisor_pid"], status.stdout)
        self.assertIn("started_at:", status.stdout)
        self.assertIn("restarts:", status.stdout)
        self.assertIn("log:", status.stdout)

        stopped = self._stop()
        self.assertEqual(stopped.returncode, 0, stopped.stderr)
        self.assertIn("worker stopped", stopped.stdout)

        after = self._status()
        self.assertEqual(after.returncode, 1, after.stdout)
        self.assertIn("status: stopped", after.stdout)

    def test_02_supervisor_restarts_child_after_unexpected_exit(self):
        started = self._start()
        self.assertEqual(started.returncode, 0, started.stderr)
        first = self._wait_for(
            lambda: self._state().get("child_pid"), "first child pid")
        self.assertEqual(self._state().get("restarts", 0), 0)
        self._kill_pid(first)

        state = self._wait_for(
            lambda: (self._state() if self._state().get("restarts", 0) >= 1
                     and self._state().get("child_pid") not in (None, first)
                     else None),
            "restart count and a new child pid")
        self.assertGreaterEqual(state["restarts"], 1)
        self.assertNotEqual(state["child_pid"], first)
        self.assertIn("restart 1 after unexpected child exit", self._log_text())

        status = self._status()
        self.assertEqual(status.returncode, 0, status.stdout)
        self.assertIn("status: running", status.stdout)
        # The counter can grow between the state read and the status call
        # because the supervisor is live, so require at least that value.
        restarts_line = [line for line in status.stdout.splitlines()
                         if line.startswith("restarts: ")][0]
        self.assertGreaterEqual(int(restarts_line.split(":", 1)[1]),
                                state["restarts"])

    def test_03_clean_stop_does_not_count_as_restart(self):
        started = self._start()
        self.assertEqual(started.returncode, 0, started.stderr)
        self._wait_for(lambda: self._state().get("child_pid"), "child pid")
        stopped = self._stop()
        self.assertEqual(stopped.returncode, 0, stopped.stderr)
        state = self._state()
        self.assertEqual(state.get("restarts", 0), 0)
        log = self._log_text()
        self.assertIn("clean stop", log)
        self.assertNotIn("restart 1 after unexpected child exit", log)
        self.assertEqual(state.get("status"), "stopped")

    def test_04_no_pid_file_after_stop(self):
        pid_file = os.path.join(self.state_dir, "worker.pid")
        started = self._start()
        self.assertEqual(started.returncode, 0, started.stderr)
        self._wait_for(lambda: os.path.exists(pid_file), "pid file")
        stopped = self._stop()
        self.assertEqual(stopped.returncode, 0, stopped.stderr)
        self.assertFalse(os.path.exists(pid_file), "pid file left behind")
        self.assertEqual(self._status().returncode, 1)


class StaleClaimRecoveryTests(WorkerServiceTestBase):
    def test_05_start_reclaims_a_stale_running_row(self):
        execution_id = self._seed_execution()
        self._mark_stale_running(execution_id)
        started = self._start()
        self.assertEqual(started.returncode, 0, started.stderr)
        row = self._wait_for(
            lambda: (self._row(execution_id)
                     if self._row(execution_id).get("status") != "running"
                     else None),
            "stale running row to leave the running state")
        # The real recover function returns a stale claim to its documented
        # state for an unknown outcome. It is not the queued state.
        self.assertEqual(row["status"], "unknown")
        error = json.loads(row["error_json"] or "{}")
        self.assertEqual(error.get("reason"), "stale heartbeat")


if __name__ == "__main__":
    unittest.main()
