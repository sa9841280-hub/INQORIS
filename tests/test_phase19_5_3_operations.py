"""Phase 19.5.3 operation contract tests.

Run:
    CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest tests.test_phase19_5_3_operations -v
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest

from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.db import Database
from chaosmind.collab.execution_lifecycle import run_execution
from chaosmind.collab.execution_worker import ExecutionWorker, WorkerConfig
from chaosmind.collab.operations import Operation, get, names, register
from chaosmind.collab.service import PlatformService


class OperationsTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="p19-5-3o-")
        self.db_path = os.path.join(self.tmp.name, "platform.db")
        self.storage_dir = os.path.join(self.tmp.name, "uploads")
        self.svc = PlatformService(db_path=self.db_path, storage_dir=self.storage_dir)
        reg = self.svc.register("user", "admin@example.com", "password123")
        self.actor_id = reg["user"]["id"]
        self.token = reg["token"]
        self.api = PlatformAPI(self.svc)
        self.project = self.svc.create_project(
            self.actor_id, "Operations Project", visibility="private")
        self.project_id = self.project["id"]
        self._extra_dbs = []

    def tearDown(self):
        for db in self._extra_dbs:
            try:
                db.close()
            except Exception:
                pass
        try:
            self.svc.close()
        except Exception:
            pass
        self.tmp.cleanup()

    def _create(self, key, request):
        payload = {
            "domain": "software_debugging",
            "request": request,
            "idempotency_key": key,
            "max_attempts": 3,
        }
        status, _, body = self.api.dispatch(
            "POST",
            "/api/projects/{}/executions".format(self.project_id),
            headers={"Authorization": "Bearer " + self.token,
                     "Content-Type": "application/json"},
            body=json.dumps(payload).encode("utf-8"))
        self.assertEqual(status, 201, body)
        return json.loads(body.decode("utf-8"))["id"]

    def _row(self, eid):
        with self.svc.db.transaction() as conn:
            found = conn.execute(
                "SELECT * FROM workflow_executions WHERE id = ?", (eid,)).fetchone()
            return dict(found) if found is not None else None

    def _count_problem_workflows(self, workflow_id=None):
        with self.svc.db.transaction() as conn:
            if workflow_id is None:
                return conn.execute(
                    "SELECT COUNT(*) AS n FROM problem_workflows").fetchone()["n"]
            return conn.execute(
                "SELECT COUNT(*) AS n FROM problem_workflows WHERE id = ?",
                (workflow_id,)).fetchone()["n"]


class OperationsTests(OperationsTestBase):
    def test_01_get_unknown_name_raises_lookup_error_with_known_names(self):
        with self.assertRaises(LookupError) as ctx:
            get("does.not.exist")
        message = str(ctx.exception)
        self.assertIn("does.not.exist", message)
        self.assertIn("workflow.execution", message)

    def test_02_names_contains_workflow_execution(self):
        listed = names()
        self.assertIsInstance(listed, list)
        self.assertIn("workflow.execution", listed)

    def test_03_validate_rejects_unknown_key_and_names_it(self):
        op = get("workflow.execution")
        errors = op.validate({"bogus": 1})
        self.assertTrue(errors)
        self.assertTrue(any("bogus" in e for e in errors), errors)

    def test_04_validate_rejects_raw_string_parts_and_part_without_id(self):
        op = get("workflow.execution")
        errors = op.validate({"parts": ["s1", "s2"]})
        self.assertTrue(errors)
        self.assertTrue(any("parts" in e for e in errors), errors)
        self.assertIn("object", " ".join(errors).lower())
        errors = op.validate({"parts": [{"title": "no id"}]})
        self.assertTrue(errors)
        self.assertTrue(any("id" in e for e in errors), errors)
        errors = op.validate({"parts": [{"id": 5}]})
        self.assertTrue(errors)
        self.assertTrue(any("id" in e for e in errors), errors)

    def test_05_validate_accepts_empty_request_and_correct_parts(self):
        op = get("workflow.execution")
        self.assertEqual(op.validate({}), [])
        request = {
            "parts": [{"id": "p1", "title": "Part one"}],
            "seed": 1,
            "n_candidates": 2,
            "budget": 10,
            "tolerance": 0,
            "strategy": "all",
        }
        self.assertEqual(op.validate(request), [])

    def test_06_real_run_through_operation_succeeds_with_workflow_row(self):
        op = get("workflow.execution")
        self.assertIsInstance(op, Operation)
        self.assertEqual(op.validate({}), [])
        eid = self._create("op-run", {})
        result = run_execution(self.svc.db, eid)
        self.assertEqual(result["status"], "succeeded")
        row = self._row(eid)
        self.assertEqual(row["status"], "succeeded")
        self.assertIsNotNone(row["workflow_id"])
        self.assertIsNone(row["failure_code"])
        self.assertEqual(self._count_problem_workflows(row["workflow_id"]), 1)

    def test_07_invalid_request_through_run_execution_fails_before_runner(self):
        # No runner mock: the real default runner would create a problem_workflows
        # row and set started_at/workflow_id. Neither must happen here.
        eid = self._create("op-invalid", {"bogus": 1})
        result = run_execution(self.svc.db, eid)
        self.assertEqual(result["status"], "failed")
        row = self._row(eid)
        self.assertNotEqual(row["status"], "running")
        self.assertEqual(row["status"], "failed")
        self.assertIsNone(row["started_at"])
        self.assertIsNone(row["workflow_id"])
        self.assertIsNone(row["result_json"])
        self.assertIsNotNone(row["failure_code"])
        self.assertIsNotNone(row["error_json"])
        error = json.loads(row["error_json"])
        self.assertEqual(error["type"], "KeyError")
        self.assertIn("bogus", error["message"])
        self.assertEqual(self._count_problem_workflows(), 0)
        with self.svc.db.transaction() as conn:
            running = conn.execute(
                "SELECT COUNT(*) AS n FROM workflow_executions WHERE status = 'running'"
            ).fetchone()["n"]
        self.assertEqual(running, 0)

    def test_08_background_worker_drains_queued_row_through_operation(self):
        eid = self._create("op-worker", {})
        db = Database(self.db_path)
        self._extra_dbs.append(db)
        worker = ExecutionWorker(
            db, config=WorkerConfig(threads=1, poll_interval=0.05, job_timeout=60.0))
        worker.run_once()
        stats = worker.stats()
        self.assertEqual(stats["claimed"], 1)
        self.assertEqual(stats["succeeded"], 1)
        row = self._row(eid)
        self.assertEqual(row["status"], "succeeded")
        self.assertIsNotNone(row["workflow_id"])
        self.assertEqual(self._count_problem_workflows(row["workflow_id"]), 1)

    def test_09_validate_rejects_non_integer_numbers_and_non_string_strategy(self):
        op = get("workflow.execution")
        for field in ("seed", "n_candidates", "budget", "tolerance"):
            for value in ("1", 1.5, True):
                errors = op.validate({field: value})
                self.assertTrue(errors, (field, value))
                self.assertTrue(any(field in e for e in errors), (field, value, errors))
        errors = op.validate({"strategy": 5})
        self.assertTrue(errors)
        self.assertTrue(any("strategy" in e for e in errors), errors)


if __name__ == "__main__":
    unittest.main()
