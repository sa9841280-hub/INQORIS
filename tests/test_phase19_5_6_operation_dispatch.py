"""Phase 19.5.6 operation dispatch tests.

Uses real SQLite and the real HTTP server layer. No mocks.

A TEST OPERATION is registered at module import time. It is not a business
operation; it only records calls and returns a small result so this file can
prove that the stored operation name is dispatched from create to run, retry
and the worker.

Run:
    CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest tests.test_phase19_5_6_operation_dispatch -v
"""
from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from chaosmind.collab.db import Database
from chaosmind.collab.execution_lifecycle import get_execution, list_executions
from chaosmind.collab.execution_worker import ExecutionWorker, WorkerConfig
from chaosmind.collab.migrations import MIGRATIONS
from chaosmind.collab.operations import Operation, names as operation_names, register
from chaosmind.collab.server import create_server


TEST_OPERATION_NAME = "test.recording_operation"


class RecordingOperation(Operation):
    """TEST OPERATION ONLY (not a business operation).

    It records each call, can fail once for a retry test, and returns a small
    deterministic result dict.
    """

    name = TEST_OPERATION_NAME

    def __init__(self):
        self.calls = []
        self.fail_once_ids = set()

    def reset(self):
        self.calls = []
        self.fail_once_ids = set()

    def validate(self, request):
        if not isinstance(request, dict):
            return ["request must be an object"]
        return []

    def run(self, context, request):
        execution_id = context.get("execution_id")
        self.calls.append({
            "execution_id": execution_id,
            "domain": context.get("domain"),
            "request": request,
        })
        if execution_id in self.fail_once_ids:
            self.fail_once_ids.discard(execution_id)
            raise RuntimeError("test operation failed once")
        return {
            "test_operation": self.name,
            "value": request.get("value"),
            "calls_so_far": len(self.calls),
        }


TEST_OPERATION = register(RecordingOperation())


class OperationDispatchTestBase(unittest.TestCase):
    def setUp(self):
        TEST_OPERATION.reset()
        self.tmp = tempfile.TemporaryDirectory(prefix="p19-5-6-")
        self.addCleanup(self.tmp.cleanup)
        self.httpd, self.svc = create_server(
            db_path=os.path.join(self.tmp.name, "platform.db"),
            storage_dir=os.path.join(self.tmp.name, "uploads"),
            host="127.0.0.1", port=0)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop_server)
        self.base = "http://127.0.0.1:%d" % self.httpd.server_address[1]
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        status, _, reg = self._json("POST", "/api/auth/register", {
            "username": "opdispatch", "email": "opdispatch@example.com",
            "password": "password123"})
        self.assertEqual(status, 201, reg)
        self.token = reg["token"]
        status, _, project = self._json("POST", "/api/projects", {
            "name": "Operation Dispatch Project", "visibility": "private"},
            token=self.token)
        self.assertEqual(status, 201, project)
        self.project_id = project["id"]

    def _stop_server(self):
        try:
            self.httpd.shutdown()
        except Exception:
            pass
        try:
            self.httpd.server_close()
        except Exception:
            pass
        self.thread.join(timeout=5)
        try:
            self.svc.close()
        except Exception:
            pass

    def _json(self, method, path, body=None, token=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", "Bearer " + token)
        try:
            with self.opener.open(req) as resp:
                return resp.status, dict(resp.headers), json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, dict(exc.headers), json.loads(exc.read().decode("utf-8"))

    def _create(self, key, request=None, operation=None, max_attempts=3):
        body = {"domain": "software_debugging",
                "request": {} if request is None else request,
                "idempotency_key": key, "max_attempts": max_attempts}
        if operation is not None:
            body["operation"] = operation
        return self._json(
            "POST", "/api/projects/%s/executions" % self.project_id,
            body, token=self.token)

    def _row(self, execution_id):
        with self.svc.db.transaction() as conn:
            found = conn.execute(
                "SELECT * FROM workflow_executions WHERE id = ?",
                (execution_id,)).fetchone()
            return dict(found) if found is not None else None

    def _problem_workflow_count(self):
        with self.svc.db.transaction() as conn:
            return conn.execute(
                "SELECT COUNT(*) AS n FROM problem_workflows").fetchone()["n"]


class OperationDispatchTests(OperationDispatchTestBase):
    def test_01_unknown_operation_returns_400_naming_known_names(self):
        status, _, body = self._create("unknown-op", operation="does.not.exist")
        self.assertEqual(status, 400, body)
        message = body["error"]["message"]
        self.assertIn("does.not.exist", message)
        self.assertIn("workflow.execution", message)
        for known in operation_names():
            self.assertIn(known, message)
        self.assertEqual(TEST_OPERATION.calls, [])

    def test_02_known_operation_stored_and_returned_everywhere(self):
        status, _, created = self._create(
            "known-op", request={"value": 11}, operation=TEST_OPERATION_NAME)
        self.assertEqual(status, 201, created)
        self.assertEqual(created["operation"], TEST_OPERATION_NAME)
        execution_id = created["id"]
        row = self._row(execution_id)
        self.assertEqual(row["operation"], TEST_OPERATION_NAME)
        status, _, listed = self._json(
            "GET", "/api/projects/%s/executions?limit=50" % self.project_id,
            token=self.token)
        self.assertEqual(status, 200, listed)
        item = listed["results"][0]
        self.assertEqual(item["operation"], TEST_OPERATION_NAME)
        status, _, got = self._json(
            "GET", "/api/executions/%s" % execution_id, token=self.token)
        self.assertEqual(status, 200, got)
        self.assertEqual(got["operation"], TEST_OPERATION_NAME)

    def test_03_test_operation_receives_request_and_result_is_persisted(self):
        status, _, created = self._create(
            "run-custom", request={"value": 7}, operation=TEST_OPERATION_NAME)
        self.assertEqual(status, 201, created)
        execution_id = created["id"]
        status, _, ran = self._json(
            "POST", "/api/executions/%s/run" % execution_id, {},
            token=self.token)
        self.assertEqual(status, 200, ran)
        self.assertEqual(ran["status"], "succeeded")
        row = self._row(execution_id)
        self.assertEqual(row["status"], "succeeded")
        self.assertEqual(row["operation"], TEST_OPERATION_NAME)
        result = json.loads(row["result_json"])
        self.assertEqual(result["test_operation"], TEST_OPERATION_NAME)
        self.assertEqual(result["value"], 7)
        self.assertEqual(len(TEST_OPERATION.calls), 1)
        call = TEST_OPERATION.calls[0]
        self.assertEqual(call["execution_id"], execution_id)
        self.assertEqual(call["domain"], "software_debugging")
        self.assertEqual(call["request"], {"value": 7})
        self.assertEqual(self._problem_workflow_count(), 0)

    def test_04_retry_dispatches_to_stored_operation(self):
        status, _, created = self._create(
            "retry-custom", request={"value": 21, "fail_once": True},
            operation=TEST_OPERATION_NAME, max_attempts=3)
        self.assertEqual(status, 201, created)
        execution_id = created["id"]
        TEST_OPERATION.fail_once_ids.add(execution_id)
        status, _, ran = self._json(
            "POST", "/api/executions/%s/run" % execution_id, {},
            token=self.token)
        self.assertEqual(status, 200, ran)
        self.assertEqual(ran["status"], "failed")
        self.assertEqual(self._row(execution_id)["status"], "failed")
        self.assertEqual(len(TEST_OPERATION.calls), 1)
        status, _, retried = self._json(
            "POST", "/api/executions/%s/retry" % execution_id, {},
            token=self.token)
        self.assertEqual(status, 200, retried)
        self.assertEqual(retried["status"], "succeeded")
        row = self._row(execution_id)
        self.assertEqual(row["status"], "succeeded")
        self.assertEqual(row["operation"], TEST_OPERATION_NAME)
        self.assertEqual(row["attempt_count"], 1)
        self.assertEqual(len(TEST_OPERATION.calls), 2)
        self.assertEqual(TEST_OPERATION.calls[1]["execution_id"], execution_id)
        result = json.loads(row["result_json"])
        self.assertEqual(result["test_operation"], TEST_OPERATION_NAME)
        self.assertEqual(result["value"], 21)

    def test_05_worker_run_once_dispatches_to_stored_operation(self):
        status, _, created = self._create(
            "worker-custom", request={"value": "worker"},
            operation=TEST_OPERATION_NAME)
        self.assertEqual(status, 201, created)
        execution_id = created["id"]
        db = Database(os.path.join(self.tmp.name, "platform.db"))
        self.addCleanup(db.close)
        worker = ExecutionWorker(
            db, config=WorkerConfig(threads=1, poll_interval=0.05, job_timeout=60.0))
        stats = worker.run_once()
        self.assertEqual(stats["claimed"], 1)
        self.assertEqual(stats["succeeded"], 1)
        self.assertEqual(stats["failed"], 0)
        row = self._row(execution_id)
        self.assertEqual(row["status"], "succeeded")
        self.assertEqual(row["operation"], TEST_OPERATION_NAME)
        result = json.loads(row["result_json"])
        self.assertEqual(result["test_operation"], TEST_OPERATION_NAME)
        self.assertEqual(result["value"], "worker")
        self.assertEqual(len(TEST_OPERATION.calls), 1)
        self.assertEqual(TEST_OPERATION.calls[0]["execution_id"], execution_id)
        self.assertEqual(self._problem_workflow_count(), 0)

    def test_06_default_operation_and_real_e2e_run_succeeds(self):
        status, _, created = self._create("default-op", request={})
        self.assertEqual(status, 201, created)
        self.assertEqual(created["operation"], "workflow.execution")
        execution_id = created["id"]
        row = self._row(execution_id)
        self.assertEqual(row["operation"], "workflow.execution")
        status, _, ran = self._json(
            "POST", "/api/executions/%s/run" % execution_id, {},
            token=self.token)
        self.assertEqual(status, 200, ran)
        self.assertEqual(ran["status"], "succeeded")
        row = self._row(execution_id)
        self.assertEqual(row["status"], "succeeded")
        self.assertIsNotNone(row["workflow_id"])
        self.assertEqual(self._problem_workflow_count(), 1)
        with self.svc.db.transaction() as conn:
            wf = conn.execute(
                "SELECT id, project_id, status FROM problem_workflows WHERE id = ?",
                (row["workflow_id"],)).fetchone()
        self.assertIsNotNone(wf)
        self.assertEqual(wf["project_id"], self.project_id)
        self.assertEqual(wf["status"], "completed")

    def test_07_fresh_database_schema_30_has_operation_default(self):
        db = Database(os.path.join(self.tmp.name, "fresh.sqlite"))
        self.addCleanup(db.close)
        self.assertEqual(db.schema_version(), 31)
        conn = db.connect()
        columns = {row[1]: row for row in conn.execute(
            "PRAGMA table_info(workflow_executions)")}
        self.assertIn("operation", columns)
        self.assertEqual(columns["operation"][4], "'workflow.execution'")
        versions = [r[0] for r in conn.execute(
            "SELECT version FROM schema_migrations ORDER BY version")]
        self.assertEqual(versions, list(range(1, 32)))

    def test_08_upgrade_from_schema_28_keeps_rows_with_default_operation(self):
        path = os.path.join(self.tmp.name, "upgrade.sqlite")
        conn = sqlite3.connect(path)
        try:
            conn.executescript(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                "version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)")
            conn.commit()
            for version, name, sql in MIGRATIONS:
                if version > 28:
                    break
                conn.executescript(sql)
                conn.execute(
                    "INSERT INTO schema_migrations(version, name, applied_at) "
                    "VALUES (?, ?, datetime('now'))", (version, name))
            conn.execute(
                "INSERT INTO users (id, username, email, display_name, bio, "
                "password_hash, password_salt, password_iterations, is_active, "
                "created_at, updated_at) VALUES "
                "('user-old', 'olduser', 'old@example.com', 'Old User', '', "
                "'h', 's', 0, 1, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')")
            conn.execute(
                "INSERT INTO projects (id, slug, name, description, owner_id, "
                "org_id, team_id, visibility, status, category, tags_json, "
                "created_at, updated_at, archived_at) VALUES "
                "('proj-old', 'proj-old', 'Old Project', '', 'user-old', NULL, "
                "NULL, 'private', 'active', NULL, '[]', "
                "'2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z', NULL)")
            conn.execute(
                "INSERT INTO workflow_executions (id, project_id, actor_id, "
                "domain, status, idempotency_key, request_json, created_at, "
                "updated_at) VALUES ('exec-old', 'proj-old', 'user-old', "
                "'software_debugging', 'queued', 'old-key', '{}', "
                "'2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')")
            conn.commit()
            self.assertEqual(
                conn.execute("SELECT MAX(version) FROM schema_migrations")
                .fetchone()[0], 28)
            columns = [r[1] for r in conn.execute(
                "PRAGMA table_info(workflow_executions)")]
            self.assertNotIn("operation", columns)
        finally:
            conn.close()
        db = Database(path)
        self.addCleanup(db.close)
        self.assertEqual(db.schema_version(), 31)
        row = get_execution(db, "exec-old")
        self.assertEqual(row["operation"], "workflow.execution")
        self.assertEqual(row["status"], "queued")
        rows = list_executions(db, "proj-old")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], "exec-old")
        self.assertEqual(rows[0]["operation"], "workflow.execution")


if __name__ == "__main__":
    unittest.main()
