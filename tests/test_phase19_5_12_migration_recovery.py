"""Phase 19.5.12 migration and recovery tests on real databases.

Real SQLite files, the real migration list, the real worker module and real
child processes. No mocks.

Run:
    CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest tests.test_phase19_5_12_migration_recovery -v
"""
from __future__ import annotations

import json
import os
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request

from chaosmind.collab.db import Database
from chaosmind.collab.errors import PlatformError
from chaosmind.collab.execution_lifecycle import (
    claim_execution,
    get_execution,
    record_failure,
    recover_stale_executions,
    retry_run,
)
from chaosmind.collab.operation_workflows import list_execution_steps
from chaosmind.collab.migrations import MIGRATIONS
from chaosmind.collab.server import create_server
from chaosmind.collab.workflow_execution import recover_executions


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(REPO_ROOT, "src")

REQUIRED_TABLES = (
    "workflow_executions",
    "workflow_execution_steps",
    "workflow_execution_keys",
    "problem_workflows",
)


def _child_env(db_path):
    env = os.environ.copy()
    parts = [p for p in env.get("PYTHONPATH", "").split(os.pathsep) if p]
    if SRC_DIR not in parts:
        parts.insert(0, SRC_DIR)
    env["PYTHONPATH"] = os.pathsep.join(parts)
    env["CHAOSMIND_DB_PATH"] = db_path
    return env


def _build_old_database(path, max_version):
    """Handwritten old database: apply only migrations up to max_version."""
    conn = sqlite3.connect(path)
    try:
        conn.execute(
            "CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, "
            "name TEXT NOT NULL, applied_at TEXT NOT NULL)")
        for version, name, sql in MIGRATIONS:
            if version > max_version:
                continue
            conn.executescript(sql)
            conn.execute(
                "INSERT INTO schema_migrations(version, name, applied_at) "
                "VALUES (?, ?, datetime('now'))", (version, name))
        conn.commit()
    finally:
        conn.close()


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(
            prefix="p19-5-12-mig-", ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "platform.db")

    def _tables(self, conn):
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
        return {row[0] for row in rows}

    def test_01_fresh_database_reaches_version_30_with_required_tables(self):
        db = Database(self.db_path)
        try:
            self.assertEqual(db.schema_version(), 30)
        finally:
            db.close()
        conn = sqlite3.connect(self.db_path)
        try:
            tables = self._tables(conn)
            for name in REQUIRED_TABLES:
                self.assertIn(name, tables)
            columns = {row[1] for row in conn.execute(
                "PRAGMA table_info(workflow_executions)").fetchall()}
            for column in ("id", "project_id", "actor_id", "operation", "status",
                           "attempt_count", "max_attempts", "request_json",
                           "result_json", "error_json", "created_at",
                           "heartbeat_at"):
                self.assertIn(column, columns)
            steps = {row[1] for row in conn.execute(
                "PRAGMA table_info(workflow_execution_steps)").fetchall()}
            for column in ("execution_id", "step_name", "operation", "status",
                           "attempt", "started_at", "finished_at", "error"):
                self.assertIn(column, steps)
        finally:
            conn.close()

    def _upgrade_from(self, max_version, row_id, operation=None):
        _build_old_database(self.db_path, max_version)
        conn = sqlite3.connect(self.db_path)
        try:
            columns = ["id", "project_id", "actor_id", "domain", "status",
                       "attempt_count", "max_attempts", "idempotency_key",
                       "request_json", "result_json", "created_at", "updated_at"]
            values = [row_id, "p-old", "u-old", "software_debugging", "succeeded",
                      1, 3, "old-key", json.dumps({"seed": 1}),
                      json.dumps({"summary": "old-ok"}), "2026-01-01T00:00:00Z",
                      "2026-01-01T00:00:01Z"]
            if operation is not None:
                columns.append("operation")
                values.append(operation)
            conn.execute(
                "INSERT INTO workflow_executions (%s) VALUES (%s)"
                % (", ".join(columns), ", ".join("?" for _ in columns)), values)
            conn.commit()
        finally:
            conn.close()
        db = Database(self.db_path)
        self.addCleanup(db.close)
        self.assertEqual(db.schema_version(), 30)
        row = get_execution(db, row_id)
        self.assertEqual(row["id"], row_id)
        self.assertEqual(row["status"], "succeeded")
        self.assertEqual(json.loads(row["result_json"])["summary"], "old-ok")
        self.assertEqual(list_execution_steps(db, row_id), [])
        return row

    def test_02_version_28_upgrade_keeps_execution_row(self):
        row = self._upgrade_from(28, "old-28")
        self.assertEqual(row["operation"], "workflow.execution")

    def test_03_version_29_upgrade_keeps_execution_row_and_operation(self):
        row = self._upgrade_from(29, "old-29", operation="code.review.static")
        self.assertEqual(row["operation"], "code.review.static")


class _SeededDatabase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(
            prefix="p19-5-12-rec-", ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "platform.db")
        self.owner_id, self.execution_id = self._seed_execution()
        self.addCleanup(self._kill_children)

    def _kill_children(self):
        for proc in getattr(self, "_children", []):
            try:
                if proc.poll() is None:
                    if os.name == "nt":
                        subprocess.run(["taskkill", "/F", "/T", "/PID",
                                        str(proc.pid)], capture_output=True,
                                       check=False)
                    else:
                        os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except Exception:
                pass

    def _seed_execution(self):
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
                "username": "mig", "email": "mig@example.com",
                "password": "password123"})
            project = call("POST", "/api/projects", {
                "name": "Migration Project", "visibility": "private"},
                reg["token"])
            created = call(
                "POST", "/api/projects/%s/executions" % project["id"],
                {"domain": "software_debugging", "request": {"seed": 9},
                 "idempotency_key": "mig-row", "max_attempts": 3},
                reg["token"])
            with svc.db.transaction() as conn:
                owner = conn.execute(
                    "SELECT owner_id FROM projects WHERE id = ?",
                    (project["id"],)).fetchone()["owner_id"]
            return owner, created["id"]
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

    def _db(self):
        db = Database(self.db_path)
        self.addCleanup(db.close)
        return db

    def _row(self, execution_id):
        db = self._db()
        with db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM workflow_executions WHERE id = ?",
                (execution_id,)).fetchone()
        return dict(row) if row is not None else {}

    def _wait_for(self, predicate, label, timeout=30.0):
        deadline = time.time() + timeout
        last = None
        while time.time() < deadline:
            last = predicate()
            if last:
                return last
            time.sleep(0.1)
        self.fail("timed out waiting for %s; last value: %r" % (label, last))

    def _start_holder(self):
        """Real child process: claim the row, then sleep without finishing."""
        script = os.path.join(self.tmp.name, "holder.py")
        with open(script, "w", encoding="utf-8") as handle:
            handle.write(
                "import sys, time\n"
                "from chaosmind.collab.db import Database\n"
                "from chaosmind.collab.execution_lifecycle import claim_execution\n"
                "db = Database(sys.argv[1])\n"
                "won = claim_execution(db, sys.argv[2])\n"
                "print('claimed' if won else 'lost', flush=True)\n"
                "time.sleep(120)\n")
        proc = subprocess.Popen(
            [sys.executable, script, self.db_path, self.execution_id],
            env=_child_env(self.db_path), cwd=REPO_ROOT,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            start_new_session=(os.name != "nt"))
        self._children = getattr(self, "_children", []) + [proc]
        self._wait_for(lambda: proc.stdout.readline().strip() == "claimed",
                       "holder claim", timeout=30.0)
        self._wait_for(
            lambda: self._row(self.execution_id).get("status") == "running",
            "row claimed by the holder")
        return proc

    def _kill(self, proc):
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                           capture_output=True, check=False)
        else:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except OSError:
                pass
        try:
            proc.wait(timeout=15)
        except Exception:
            pass
        try:
            if proc.stdout is not None:
                proc.stdout.close()
        except Exception:
            pass


class RecoveryTests(_SeededDatabase):
    def test_04_crash_before_finish_then_recover_marks_unknown(self):
        holder = self._start_holder()
        self._kill(holder)
        # The claim happened hours before recovery, so age the heartbeat.
        db = self._db()
        with db.immediate_transaction() as conn:
            conn.execute(
                "UPDATE workflow_executions SET heartbeat_at = '2026-01-01T00:00:00Z' "
                "WHERE id = ?", (self.execution_id,))
            conn.commit()
        recovered = recover_stale_executions(db, timeout_seconds=300)
        self.assertEqual(recovered, [self.execution_id])
        row = self._row(self.execution_id)
        self.assertEqual(row["status"], "unknown")
        self.assertNotEqual(row["status"], "succeeded")
        self.assertIsNone(row["result_json"])
        error = json.loads(row["error_json"])
        self.assertEqual(error["reason"], "stale heartbeat")

    def test_05_retry_after_recovery_follows_the_real_rules(self):
        holder = self._start_holder()
        self._kill(holder)
        db = self._db()
        with db.immediate_transaction() as conn:
            conn.execute(
                "UPDATE workflow_executions SET heartbeat_at = '2026-01-01T00:00:00Z' "
                "WHERE id = ?", (self.execution_id,))
            conn.commit()
        recover_stale_executions(db, timeout_seconds=300)
        self.assertEqual(self._row(self.execution_id)["status"], "unknown")
        # The real retry rule refuses an unknown outcome.
        with self.assertRaises(PlatformError) as caught:
            retry_run(db, execution_id=self.execution_id, actor_id=self.owner_id)
        self.assertIn("unknown", str(caught.exception).lower())
        # A failed run is retryable and writes its result once.
        new_id = self._second_execution()
        record_failure(db, new_id, ValueError("boom"))
        self.assertEqual(self._row(new_id)["status"], "failed")
        result = retry_run(db, execution_id=new_id, actor_id=self.owner_id)
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(result["attempt_count"], 1)
        self.assertIsNotNone(result["result_json"])
        self.assertTrue(json.loads(result["result_json"])["workflow_id"])
        self.assertEqual(self._problem_workflow_rows(new_id), 1)

    def _second_execution(self):
        httpd, svc = create_server(
            db_path=self.db_path,
            storage_dir=os.path.join(self.tmp.name, "uploads2"),
            host="127.0.0.1", port=0)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        base = "http://127.0.0.1:%d" % httpd.server_address[1]
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            def call(method, path, body=None, token=None):
                data = json.dumps(body).encode("utf-8") if body is not None else None
                req = urllib.request.Request(base + path, data=data, method=method)
                req.add_header("Content-Type", "application/json")
                if token:
                    req.add_header("Authorization", "Bearer " + token)
                with opener.open(req) as resp:
                    return json.loads(resp.read().decode("utf-8"))

            login = call("POST", "/api/auth/login",
                         {"identifier": "mig", "password": "password123"})
            token = login["token"]
            with svc.db.transaction() as conn:
                project_id = conn.execute(
                    "SELECT id FROM projects LIMIT 1").fetchone()["id"]
            created = call(
                "POST", "/api/projects/%s/executions" % project_id,
                {"domain": "software_debugging", "request": {"seed": 11},
                 "idempotency_key": "mig-retry", "max_attempts": 3}, token)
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

    def _problem_workflow_rows(self, execution_id):
        db = self._db()
        with db.transaction() as conn:
            return conn.execute(
                "SELECT COUNT(*) AS n FROM problem_workflows "
                "WHERE config_json LIKE ?", ("%" + execution_id + "%",)
            ).fetchone()["n"]

    def test_06_second_worker_does_not_run_a_held_row(self):
        holder = self._start_holder()
        proc = subprocess.run(
            [sys.executable, "-m", "chaosmind.collab.execution_worker",
             "--once", "--db", self.db_path],
            cwd=REPO_ROOT, env=_child_env(self.db_path), capture_output=True,
            text=True, timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        stats = json.loads(proc.stderr.strip().splitlines()[-1])
        self.assertEqual(stats["claimed"], 0, stats)
        self.assertEqual(stats["succeeded"], 0, stats)
        row = self._row(self.execution_id)
        self.assertEqual(row["status"], "running")
        self.assertIsNone(row["result_json"])
        self._kill(holder)


class WorkflowKeyRecoveryTests(unittest.TestCase):
    def test_07_zero_timeout_recovers_without_wall_clock_order(self):
        tmp = tempfile.TemporaryDirectory(
            prefix="p19-5-12-zero-", ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        db = Database(os.path.join(tmp.name, "platform.db"))
        self.addCleanup(db.close)
        from chaosmind.collab.workflow_execution import start_execution

        start_execution(db, scope_id="p1", execution_type="wf",
                        idempotency_key="zero", request_data={"a": "r"})
        with db.transaction() as conn:
            conn.execute(
                "UPDATE workflow_execution_keys SET status = 'in_progress' "
                "WHERE scope_id = 'p1' AND execution_type = 'wf' AND key = 'zero'")
        # A clock reading in the past must not hide a stale row at timeout 0.
        self.assertEqual(
            recover_executions(db, timeout_seconds=0, now=time.time() - 3600), 1)
        with db.transaction() as conn:
            row = conn.execute(
                "SELECT status FROM workflow_execution_keys "
                "WHERE scope_id = 'p1' AND execution_type = 'wf' AND key = 'zero'"
            ).fetchone()
        self.assertEqual(row["status"], "abandoned")
        # A positive timeout still uses the clock.
        start_execution(db, scope_id="p1", execution_type="wf",
                        idempotency_key="later", request_data={"a": "r"})
        self.assertEqual(recover_executions(db, timeout_seconds=300), 0)


if __name__ == "__main__":
    unittest.main()
