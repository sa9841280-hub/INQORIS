"""Phase 19.5.9 async execution tests.

Uses real SQLite, the real HTTP server and a real workflow.execution run.
No mocks.
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from chaosmind.collab.db import Database
from chaosmind.collab.execution_lifecycle import create_execution, get_execution, run_execution
from chaosmind.collab.execution_worker import ExecutionWorker, WorkerConfig
from chaosmind.collab.operations import Operation, register
from chaosmind.collab.server import create_server


class CounterOperation(Operation):
    """Real counter file: records each run so concurrency can be proven."""

    name = "test.counter_operation"

    def __init__(self, counter_path):
        self.counter_path = counter_path

    def validate(self, request):
        if not isinstance(request, dict):
            return ["request must be an object"]
        return []

    def run(self, context, request):
        with open(self.counter_path, "a", encoding="utf-8") as handle:
            handle.write("run\n")
        return {"counter_operation": self.name}


COUNTER_OP = CounterOperation(os.path.join(tempfile.gettempdir(), "inqoris_counter"))
register(COUNTER_OP)


class AsyncExecutionTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="p19-5-9-")
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "platform.db")
        self.httpd, self.svc = create_server(
            db_path=self.db_path,
            storage_dir=os.path.join(self.tmp.name, "uploads"),
            host="127.0.0.1", port=0)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop_server)
        self.base_url = "http://127.0.0.1:%d" % self.httpd.server_address[1]
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        suffix = os.urandom(4).hex()
        status, _, reg = self._json("POST", "/api/auth/register", {
            "username": "async_" + suffix,
            "email": "async_" + suffix + "@example.com",
            "password": "password123"})
        self.assertEqual(status, 201, reg)
        self.token = reg["token"]
        status, _, project = self._json("POST", "/api/projects", {
            "name": "Async Project", "visibility": "private"},
            token=self.token)
        self.assertEqual(status, 201, project)
        self.project_id = project["id"]
        self.counter_path = os.path.join(self.tmp.name, "counter.txt")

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
        req = urllib.request.Request(self.base_url + path, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", "Bearer " + token)
        try:
            with self.opener.open(req) as resp:
                return resp.status, dict(resp.headers), json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, dict(exc.headers), json.loads(exc.read().decode("utf-8"))

    def _create(self, key, request=None, async_mode=None, operation=None):
        body = {"domain": "software_debugging",
                "request": {} if request is None else request,
                "idempotency_key": key + "-" + os.urandom(4).hex(),
                "max_attempts": 3}
        if async_mode is not None:
            body["async"] = async_mode
        if operation is not None:
            body["operation"] = operation
        return self._json("POST", "/api/projects/%s/executions" % self.project_id,
                         body, token=self.token)

    def _run(self, execution_id):
        return self._json("POST", "/api/executions/%s/run" % execution_id, {},
                         token=self.token)

    def _row(self, execution_id):
        with self.svc.db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM workflow_executions WHERE id = ?",
                (execution_id,)).fetchone()
        return dict(row) if row is not None else None

    def _owner_id(self):
        with self.svc.db.transaction() as conn:
            return conn.execute(
                "SELECT owner_id FROM projects WHERE id = ?",
                (self.project_id,)).fetchone()["owner_id"]

    def _problem_workflow_count(self):
        with self.svc.db.transaction() as conn:
            return conn.execute(
                "SELECT COUNT(*) AS n FROM problem_workflows").fetchone()["n"]

    def _worker_once(self):
        db = Database(self.db_path)
        self.addCleanup(db.close)
        worker = ExecutionWorker(
            db, config=WorkerConfig(threads=1, poll_interval=0.05, job_timeout=60.0))
        stats = worker.run_once()
        return stats


class AsyncCreateTests(AsyncExecutionTestBase):
    def test_01_async_create_returns_202_and_row_is_queued(self):
        status, _, body = self._create("async-1", {"seed": 7},
                                      async_mode=True)
        self.assertEqual(status, 202, body)
        self.assertEqual(body["status"], "queued")
        self.assertEqual(body["operation"], "workflow.execution")
        self.assertIsNotNone(body["id"])
        self.assertIn("created_at", body)
        self.assertEqual(self._row(body["id"])["status"], "queued")
        with self.svc.db.transaction() as conn:
            count = conn.execute(
                "SELECT COUNT(*) AS n FROM workflow_executions WHERE status='running'"
            ).fetchone()["n"]
        self.assertEqual(count, 0)

    def test_02_sync_create_returns_201_and_stays_queued(self):
        status, _, body = self._create("sync-1", {}, async_mode=False)
        self.assertEqual(status, 201, body)
        self.assertEqual(body["status"], "queued")
        self.assertEqual(self._row(body["id"])["status"], "queued")

    def test_03_async_false_matches_sync_codes(self):
        status, _, body = self._create("sync-2", {}, async_mode=False)
        self.assertEqual(status, 201, body)
        self.assertEqual(body["status"], "queued")
        status2, _, body2 = self._create("sync-3", {}, async_mode=None)
        self.assertEqual(status2, 201, body2)
        self.assertEqual(body2["status"], "queued")

    def test_04_async_must_be_boolean(self):
        status, _, body = self._create("bad-async", {}, async_mode="true")
        self.assertEqual(status, 400, body)
        self.assertIn("async", body["error"]["message"])
        status, _, body = self._create("bad-async2", {}, async_mode=1)
        self.assertEqual(status, 400, body)
        self.assertIn("async", body["error"]["message"])

    def test_05_unknown_key_still_refused(self):
        status, _, body = self._create("bad-key", {}, async_mode=False)
        self.assertEqual(status, 201, body)
        status, _, body = self._json(
            "POST", "/api/projects/%s/executions" % self.project_id,
            {"domain": "software_debugging", "request": {},
             "idempotency_key": "bad-key2-" + os.urandom(4).hex(),
             "max_attempts": 3, "async": True, "bogus": 1},
            token=self.token)
        self.assertEqual(status, 400, body)
        self.assertIn("bogus", body["error"]["message"])


class AsyncRunTests(AsyncExecutionTestBase):
    def test_06_worker_claims_and_finishes_with_problem_workflows_row(self):
        status, _, created = self._create("async-run", {"seed": 7},
                                         async_mode=True)
        self.assertEqual(status, 202, created)
        execution_id = created["id"]
        before = self._row(execution_id)["attempt_count"]
        stats = self._worker_once()
        self.assertEqual(stats["claimed"], 1, stats)
        self.assertEqual(stats["succeeded"], 1, stats)
        row = self._row(execution_id)
        self.assertEqual(row["status"], "succeeded")
        self.assertEqual(row["attempt_count"], before)
        self.assertEqual(self._problem_workflow_count(), 1)
        result = json.loads(row["result_json"])
        self.assertEqual(result["problem_name"], "software-debugging")
        self.assertTrue(result["intake"]["valid"])
        self.assertTrue(result["workflow_id"])

    def test_07_polling_get_shows_final_state_and_result(self):
        status, _, created = self._create("async-poll", {"seed": 7},
                                         async_mode=True)
        self.assertEqual(status, 202, created)
        execution_id = created["id"]
        status, _, running = self._json(
            "GET", "/api/executions/%s" % execution_id, token=self.token)
        self.assertEqual(status, 200, running)
        self.assertEqual(running["status"], "queued")
        self.assertEqual(self._worker_once()["succeeded"], 1)
        status, _, polled = self._json(
            "GET", "/api/executions/%s" % execution_id, token=self.token)
        self.assertEqual(status, 200, polled)
        self.assertEqual(polled["status"], "succeeded")
        self.assertIsNotNone(polled["attempt_count"])
        self.assertNotIn("result", polled)

    def test_08_failing_workflow_ends_failed(self):
        status, _, created = self._create(
            "async-fail", {"root": "/does/not/exist"}, async_mode=True)
        self.assertEqual(status, 202, created)
        execution_id = created["id"]
        self.assertEqual(self._worker_once()["failed"], 1)
        row = self._row(execution_id)
        self.assertEqual(row["status"], "failed")
        self.assertIsNotNone(row["error_json"])
        status, _, polled = self._json(
            "GET", "/api/executions/%s" % execution_id, token=self.token)
        self.assertEqual(status, 200, polled)
        self.assertEqual(polled["status"], "failed")
        self.assertIsInstance(polled["error"], str)

    def test_09_sync_run_route_still_works(self):
        status, _, created = self._create("sync-run", {})
        self.assertEqual(status, 201, created)
        execution_id = created["id"]
        status, _, ran = self._run(execution_id)
        self.assertEqual(status, 200, ran)
        self.assertEqual(ran["status"], "succeeded")
        self.assertEqual(self._row(execution_id)["status"], "succeeded")

    def test_10_unknown_operation_is_refused_at_create(self):
        from chaosmind.collab.errors import ValidationError
        bad_operation = "test.missing.operation"
        with self.assertRaises(ValidationError) as caught:
            create_execution(
                self.svc.db, project_reference=self.project_id,
                actor_id=self._owner_id(), domain="software_debugging",
                request={}, idempotency_key="unknown-op-row",
                max_attempts=3, operation=bad_operation)
        self.assertIn(bad_operation, str(caught.exception))
        with self.svc.db.transaction() as conn:
            count = conn.execute(
                "SELECT COUNT(*) AS n FROM workflow_executions"
            ).fetchone()["n"]
        self.assertEqual(count, 0)


class AsyncConcurrencyAndRecoveryTests(AsyncExecutionTestBase):
    def test_11_two_concurrent_claims_run_once(self):
        from chaosmind.collab.execution_lifecycle import (
            claim_execution, run_execution)
        register(CounterOperation(self.counter_path))
        row = create_execution(
            self.svc.db, project_reference=self.project_id,
            actor_id=self._owner_id(), domain="software_debugging",
            request={}, idempotency_key="race-row",
            max_attempts=3, operation=CounterOperation.name)
        execution_id = row["id"]
        results = []
        errors = []
        lock = threading.Lock()

        def claimant():
            try:
                db = Database(self.db_path)
                try:
                    won = claim_execution(db, execution_id)
                finally:
                    db.close()
                with lock:
                    results.append(won)
            except Exception as exc:
                with lock:
                    errors.append(exc)

        threads = [threading.Thread(target=claimant) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)
        self.assertEqual(errors, [], errors)
        self.assertEqual(sorted(1 for won in results if won), [1], results)
        self.assertEqual(self._row(execution_id)["status"], "running")
        db = Database(self.db_path)
        self.addCleanup(db.close)
        run_execution(db, execution_id, claimed=True)
        self.assertEqual(open(self.counter_path, encoding="utf-8").read().count("run"), 1)
        row = self._row(execution_id)
        self.assertEqual(row["status"], "succeeded")
        self.assertEqual(json.loads(row["result_json"])["counter_operation"],
                         CounterOperation.name)

    def test_12_fresh_server_worker_finishes_queued_row(self):
        status, _, created = self._create("async-fresh", {"seed": 7},
                                         async_mode=True)
        self.assertEqual(status, 202, created)
        self.assertEqual(self._row(created["id"])["status"], "queued")
        # Stop the old server and open a fresh app on the same SQLite file.
        self._stop_server()
        httpd, svc = create_server(
            db_path=self.db_path,
            storage_dir=os.path.join(self.tmp.name, "uploads2"),
            host="127.0.0.1", port=0)
        self.addCleanup(self._stop_new_server, httpd, svc)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.httpd, self.svc = httpd, svc
        self.base_url = "http://127.0.0.1:%d" % httpd.server_address[1]
        status, _, polled = self._json(
            "GET", "/api/executions/%s" % created["id"], token=self.token)
        self.assertEqual(status, 200, polled)
        self.assertEqual(polled["status"], "queued")
        self.assertEqual(self._worker_once()["succeeded"], 1)
        status, _, finished = self._json(
            "GET", "/api/executions/%s" % created["id"], token=self.token)
        self.assertEqual(status, 200, finished)
        self.assertEqual(finished["status"], "succeeded")

    def test_13_worker_run_once_drains_multiple_queued(self):
        ids = []
        for index in range(3):
            status, _, created = self._create(
                "async-many-%d" % index, {"seed": 7}, async_mode=True)
            self.assertEqual(status, 202, created)
            ids.append(created["id"])
        stats = self._worker_once()
        self.assertEqual(stats["claimed"], 3, stats)
        self.assertEqual(stats["succeeded"], 3, stats)
        for execution_id in ids:
            self.assertEqual(self._row(execution_id)["status"], "succeeded")
        self.assertEqual(self._problem_workflow_count(), 3)

    def _stop_new_server(self, httpd, svc):
        try:
            httpd.shutdown()
        except Exception:
            pass
        try:
            httpd.server_close()
        except Exception:
            pass
        try:
            svc.close()
        except Exception:
            pass


if __name__ == "__main__":
    unittest.main()
