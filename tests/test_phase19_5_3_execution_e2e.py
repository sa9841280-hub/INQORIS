"""Phase 19.5.3 execution lifecycle end-to-end tests.

Each test drives the HTTP API through the service to the real
run_domain_workflow. No mocked runner, no stubbed service, no patched planner.

Run:
    CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest tests.test_phase19_5_3_execution_e2e -v
"""
from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import threading
import unittest
import uuid

from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.db import Database
from chaosmind.collab.execution_lifecycle import record_unknown
from chaosmind.collab.service import PlatformService


class ExecutionE2EBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="p19-5-3-")
        self.db_path = os.path.join(self.tmp.name, "platform.db")
        self.storage_dir = os.path.join(self.tmp.name, "uploads")
        self.svc = PlatformService(db_path=self.db_path, storage_dir=self.storage_dir)
        reg = self.svc.register("user", "admin@example.com", "password123")
        self.actor_id = reg["user"]["id"]
        self.token = reg["token"]
        self.api = PlatformAPI(self.svc)
        self.project = self.svc.create_project(
            self.actor_id, "E2E Project", visibility="private")
        self.project_id = self.project["id"]

    def tearDown(self):
        try:
            self.svc.close()
        except Exception:
            pass
        self.tmp.cleanup()

    def _call(self, method, path, token=None, data=None):
        headers = {}
        body = b""
        if token:
            headers["Authorization"] = "Bearer " + token
        if data is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(data).encode()
        status, _, payload = self.api.dispatch(method, path, headers=headers, body=body)
        return status, payload

    def _post(self, path, data=None, token=None):
        return self._call("POST", path, token=token, data=data)

    def _get(self, path, token=None):
        return self._call("GET", path, token=token)

    def _create_payload(self, domain="software_debugging", request=None, key="", max_attempts=3):
        return {
            "domain": domain,
            "request": {} if request is None else request,
            "idempotency_key": key,
            "max_attempts": max_attempts,
        }

    def _create(self, domain="software_debugging", request=None, key="", max_attempts=3):
        st, payload = self._post(
            "/api/projects/{}/executions".format(self.project_id),
            self._create_payload(domain, request, key, max_attempts),
            token=self.token)
        return st, json.loads(payload.decode("utf-8"))

    def _run(self, eid):
        st, payload = self._post("/api/executions/{}/run".format(eid), token=self.token)
        return st, json.loads(payload.decode("utf-8"))

    def _row(self, eid):
        with self.svc.db.transaction() as conn:
            found = conn.execute("SELECT * FROM workflow_executions WHERE id = ?", (eid,)).fetchone()
            return dict(found) if found is not None else None

    def _count_executions(self):
        with self.svc.db.transaction() as conn:
            return conn.execute("SELECT COUNT(*) AS n FROM workflow_executions").fetchone()["n"]

    def _count_problem_workflows(self, workflow_id=None):
        with self.svc.db.transaction() as conn:
            if workflow_id is None:
                return conn.execute("SELECT COUNT(*) AS n FROM problem_workflows").fetchone()["n"]
            return conn.execute(
                "SELECT COUNT(*) AS n FROM problem_workflows WHERE id = ?",
                (workflow_id,)).fetchone()["n"]

    def _problem_workflow(self, workflow_id):
        with self.svc.db.transaction() as conn:
            found = conn.execute(
                "SELECT * FROM problem_workflows WHERE id = ?", (workflow_id,)).fetchone()
            return dict(found) if found is not None else None


class ExecutionE2ETests(ExecutionE2EBase):
    def test_01_success_run_persists_terminal_row_and_workflow(self):
        st, created = self._create(request={}, key="k1")
        self.assertEqual(st, 201)
        eid = created["id"]
        st, body = self._run(eid)
        self.assertEqual(st, 200)
        self.assertEqual(body["status"], "succeeded")
        row = self._row(eid)
        self.assertEqual(row["status"], "succeeded")
        self.assertIsNotNone(row["workflow_id"])
        self.assertEqual(row["attempt_count"], 0)
        self.assertIsNotNone(row["started_at"])
        self.assertIsNotNone(row["finished_at"])
        self.assertIsNone(row["failure_code"])
        self.assertIsNone(row["error_json"])
        self.assertEqual(self._count_problem_workflows(row["workflow_id"]), 1)
        wf = self._problem_workflow(row["workflow_id"])
        self.assertIsNotNone(wf)
        self.assertEqual(wf["project_id"], self.project_id)
        self.assertEqual(wf["status"], "completed")
        self.assertTrue(json.loads(wf["result_json"]))
        self.assertEqual(json.loads(row["result_json"])["workflow_id"], row["workflow_id"])

    def test_02_planner_defect_gives_failed_row_with_real_error(self):
        st, created = self._create(request={"parts": [{"title": "no id"}]}, key="k2")
        self.assertEqual(st, 201)
        eid = created["id"]
        st, body = self._run(eid)
        self.assertEqual(st, 200)
        self.assertEqual(body["status"], "failed")
        row = self._row(eid)
        self.assertEqual(row["status"], "failed")
        self.assertIsNotNone(row["failure_code"])
        self.assertIsNotNone(row["error_json"])
        self.assertIsNone(row["workflow_id"])
        error = json.loads(row["error_json"])
        self.assertEqual(error["type"], "KeyError")
        self.assertIn("id", error["message"].lower())
        self.assertEqual(self._count_problem_workflows(), 0)

    def test_03_invalid_input_rejected_at_api_and_no_row_written(self):
        path = "/api/projects/{}/executions".format(self.project_id)
        bad_bodies = [
            {"domain": "software_debugging", "request": {"parts": ["a", "b"]},
             "idempotency_key": "bad-parts"},
            {"domain": "software_debugging", "request": {},
             "idempotency_key": "bad-jobs", "jobs": "run"},
            {"domain": "software_debugging", "request": {"budget": "cheap"},
             "idempotency_key": "bad-budget"},
        ]
        for body in bad_bodies:
            st, payload = self._post(path, body, token=self.token)
            self.assertEqual(st, 400, body)
            parsed = json.loads(payload.decode("utf-8"))
            self.assertIn("error", parsed)
        self.assertEqual(self._count_executions(), 0)
        with self.svc.db.transaction() as conn:
            keys = conn.execute("SELECT COUNT(*) AS n FROM workflow_execution_keys").fetchone()["n"]
        self.assertEqual(keys, 0)

    def test_04_missing_execution_404_for_run_get_and_retry(self):
        missing = str(uuid.uuid4())
        st, _ = self._get("/api/executions/{}".format(missing), token=self.token)
        self.assertEqual(st, 404)
        st, _ = self._post("/api/executions/{}/run".format(missing), token=self.token)
        self.assertEqual(st, 404)
        st, _ = self._post("/api/executions/{}/retry".format(missing), token=self.token)
        self.assertEqual(st, 404)
        self.assertEqual(self._count_executions(), 0)

    def test_05_duplicate_run_settled_returns_409_and_row_unchanged(self):
        st, created = self._create(request={}, key="k5")
        eid = created["id"]
        st, _ = self._run(eid)
        self.assertEqual(st, 200)
        before = self._row(eid)
        self.assertEqual(before["status"], "succeeded")
        st, _ = self._run(eid)
        self.assertEqual(st, 409)
        after = self._row(eid)
        self.assertEqual(after, before)
        self.assertEqual(after["workflow_id"], before["workflow_id"])
        self.assertEqual(after["attempt_count"], 0)
        self.assertEqual(self._count_problem_workflows(before["workflow_id"]), 1)

    def test_06_concurrent_run_one_200_one_409_one_workflow_row(self):
        st, created = self._create(request={}, key="k6")
        eid = created["id"]
        statuses = []
        lock = threading.Lock()

        def do_run():
            st, _ = self._run(eid)
            with lock:
                statuses.append(st)

        threads = [threading.Thread(target=do_run) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(statuses), [200, 409])
        row = self._row(eid)
        self.assertEqual(row["status"], "succeeded")
        self.assertIsNotNone(row["workflow_id"])
        self.assertEqual(self._count_problem_workflows(row["workflow_id"]), 1)
        self.assertEqual(self._count_problem_workflows(), 1)

    def test_07_retry_after_failure_runs_again_and_succeeds(self):
        st, created = self._create(request={"parts": [{"title": "no id"}]},
                                   key="k7", max_attempts=3)
        eid = created["id"]
        st, _ = self._run(eid)
        self.assertEqual(st, 200)
        failed = self._row(eid)
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(failed["attempt_count"], 0)
        self.assertIsNone(failed["workflow_id"])
        # Operator corrects the stored request after the failure.
        with self.svc.db.immediate_transaction() as conn:
            conn.execute("UPDATE workflow_executions SET request_json = ? WHERE id = ?",
                         (json.dumps({}), eid))
            conn.commit()
        st, payload = self._post("/api/executions/{}/retry".format(eid), token=self.token)
        self.assertEqual(st, 200)
        parsed = json.loads(payload.decode("utf-8"))
        self.assertEqual(parsed["status"], "succeeded")
        row = self._row(eid)
        self.assertEqual(row["status"], "succeeded")
        self.assertEqual(row["attempt_count"], 1)
        self.assertIsNotNone(row["workflow_id"])
        # record_success uses COALESCE(new_workflow_id, old_workflow_id): the new run's
        # workflow_id replaces any old value (the failed run had no workflow_id yet).
        self.assertEqual(self._count_problem_workflows(row["workflow_id"]), 1)

    def test_08_retry_limit_refuses_and_row_stays_failed(self):
        st, created = self._create(request={"parts": [{"title": "no id"}]},
                                   key="k8", max_attempts=1)
        eid = created["id"]
        st, _ = self._run(eid)
        self.assertEqual(st, 200)
        st, payload = self._post("/api/executions/{}/retry".format(eid), token=self.token)
        self.assertEqual(st, 200)
        first_retry = json.loads(payload.decode("utf-8"))
        self.assertEqual(first_retry["attempt_count"], 1)
        row = self._row(eid)
        self.assertEqual(row["status"], "failed")
        self.assertEqual(row["attempt_count"], 1)
        self.assertEqual(row["attempt_count"], row["max_attempts"])
        st, payload = self._post("/api/executions/{}/retry".format(eid), token=self.token)
        self.assertEqual(st, 409)
        refused = json.loads(payload.decode("utf-8"))
        self.assertIn("Retry limit exceeded", refused["error"]["message"])
        final = self._row(eid)
        self.assertEqual(final["status"], "failed")
        self.assertEqual(final["attempt_count"], 1)

    def test_09_restart_recovery_marks_stale_running_unknown(self):
        st, created = self._create(request={}, key="k9")
        eid = created["id"]
        st, _ = self._run(eid)
        self.assertEqual(st, 200)
        ran = self._row(eid)
        self.assertEqual(ran["status"], "succeeded")
        workflow_id = ran["workflow_id"]
        old_iso = "2000-01-01T00:00:00Z"
        with self.svc.db.immediate_transaction() as conn:
            conn.execute(
                "UPDATE workflow_executions SET status = 'running', heartbeat_at = ?, finished_at = NULL WHERE id = ?",
                (old_iso, eid))
            conn.commit()
        # Simulate restart: close the DB and reopen a new Database on the same file.
        self.svc.close()
        self.svc = PlatformService(db_path=self.db_path, storage_dir=self.storage_dir)
        self.api = PlatformAPI(self.svc)
        st, payload = self._post(
            "/api/projects/{}/executions/recover".format(self.project_id),
            {"older_than_seconds": 60}, token=self.token)
        self.assertEqual(st, 200)
        recovered = json.loads(payload.decode("utf-8"))
        self.assertEqual(recovered["count"], 1)
        row = self._row(eid)
        # recover_stale_executions marks a stale running row 'unknown' with reason 'stale heartbeat'.
        self.assertEqual(row["status"], "unknown")
        self.assertEqual(json.loads(row["error_json"])["reason"], "stale heartbeat")
        self.assertEqual(row["workflow_id"], workflow_id)
        self.assertEqual(row["result_json"], ran["result_json"])
        self.assertEqual(self._count_problem_workflows(workflow_id), 1)
        self.assertEqual(self._count_problem_workflows(), 1)

    def test_10_unknown_outcome_refused_and_reconcile_never_blind_retries(self):
        st, created = self._create(request={"parts": [{"title": "no id"}]}, key="k10")
        eid = created["id"]
        st, _ = self._run(eid)
        self.assertEqual(st, 200)
        record_unknown(self.svc.db, execution_id=eid, reason="worker lost")
        row = self._row(eid)
        self.assertEqual(row["status"], "unknown")
        st, payload = self._post("/api/executions/{}/retry".format(eid), token=self.token)
        self.assertEqual(st, 409)
        refused = json.loads(payload.decode("utf-8"))
        expected_message = ("retry_run not allowed from status 'unknown'. "
                            "Only failed executions may be retried. "
                            "Unknown outcomes must be reconciled, not retried.")
        self.assertEqual(refused["error"]["message"], expected_message)
        st, payload = self._post(
            "/api/projects/{}/executions/reconcile".format(self.project_id),
            {"older_than_seconds": 0}, token=self.token)
        self.assertEqual(st, 200)
        reconciled = json.loads(payload.decode("utf-8"))
        self.assertEqual(reconciled["count"], 0)
        after = self._row(eid)
        self.assertEqual(after["status"], "unknown")
        self.assertEqual(after["attempt_count"], 0)
        self.assertEqual(json.loads(after["error_json"])["reason"], "worker lost")

    def test_11_persisted_state_survives_reopen_and_unique_constraint(self):
        st, created_ok = self._create(request={}, key="k11a")
        eid_ok = created_ok["id"]
        st, _ = self._run(eid_ok)
        self.assertEqual(st, 200)
        st, created_fail = self._create(request={"parts": [{"title": "no id"}]}, key="k11b")
        eid_fail = created_fail["id"]
        st, _ = self._run(eid_fail)
        self.assertEqual(st, 200)
        row_ok = self._row(eid_ok)
        row_fail = self._row(eid_fail)
        self.assertEqual(row_ok["status"], "succeeded")
        self.assertEqual(row_fail["status"], "failed")
        self.svc.close()
        db2 = Database(self.db_path)
        try:
            with db2.transaction() as conn:
                reopened_ok = dict(conn.execute(
                    "SELECT * FROM workflow_executions WHERE id = ?", (eid_ok,)).fetchone())
                reopened_fail = dict(conn.execute(
                    "SELECT * FROM workflow_executions WHERE id = ?", (eid_fail,)).fetchone())
            self.assertEqual(reopened_ok, row_ok)
            self.assertEqual(reopened_fail, row_fail)
            self.assertEqual(json.loads(reopened_ok["request_json"]), {})
            self.assertIsInstance(json.loads(reopened_ok["result_json"]), dict)
            self.assertEqual(json.loads(reopened_fail["error_json"])["type"], "KeyError")
            self.assertEqual(reopened_ok["idempotency_key"], "k11a")
            self.assertEqual(reopened_fail["idempotency_key"], "k11b")
            self.assertEqual(reopened_ok["attempt_count"], 0)
            self.assertEqual(reopened_fail["attempt_count"], 0)
            self.assertIsNotNone(reopened_ok["started_at"])
            self.assertIsNotNone(reopened_ok["finished_at"])
            self.assertIsNotNone(reopened_ok["heartbeat_at"])
            with self.assertRaises(sqlite3.IntegrityError):
                with db2.immediate_transaction() as conn:
                    conn.execute(
                        "INSERT INTO workflow_executions (id, project_id, actor_id, domain, status, idempotency_key, created_at, updated_at) VALUES (?, ?, ?, ?, 'queued', ?, ?, ?)",
                        (str(uuid.uuid4()), self.project_id, self.actor_id,
                         "software_debugging", "k11a",
                         "2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z"))
                    conn.commit()
        finally:
            db2.close()

    def test_12_auth_and_permission_failures_change_nothing(self):
        st, created = self._create(request={}, key="k12")
        self.assertEqual(st, 201)
        eid = created["id"]
        outsider = self.svc.register("outsider", "outsider@example.com", "password123")
        outsider_token = outsider["token"]
        before = self._row(eid)
        endpoints = [
            ("GET", "/api/executions/{}".format(eid), None),
            ("POST", "/api/executions/{}/run".format(eid), None),
            ("POST", "/api/executions/{}/retry".format(eid), None),
        ]
        for method, path, data in endpoints:
            st, _ = self._call(method, path, token=None, data=data)
            self.assertEqual(st, 401, (method, path, "no token"))
            st, _ = self._call(method, path, token="not-a-valid-token", data=data)
            self.assertEqual(st, 401, (method, path, "bad token"))
            st, _ = self._call(method, path, token=outsider_token, data=data)
            self.assertEqual(st, 403, (method, path, "non-contributor"))
        after = self._row(eid)
        self.assertEqual(after, before)
        self.assertEqual(after["status"], "queued")
        self.assertEqual(after["attempt_count"], 0)

    def test_13_duplicate_create_same_key_same_payload_200_and_different_payload_409(self):
        path = "/api/projects/{}/executions".format(self.project_id)
        payload = self._create_payload(request={"seed": 1}, key="k13")
        st, body = self._post(path, payload, token=self.token)
        self.assertEqual(st, 201)
        first = json.loads(body.decode("utf-8"))
        st, body = self._post(path, payload, token=self.token)
        self.assertEqual(st, 200)
        second = json.loads(body.decode("utf-8"))
        self.assertEqual(first["id"], second["id"])
        different = self._create_payload(request={"seed": 2}, key="k13")
        st, body = self._post(path, different, token=self.token)
        self.assertEqual(st, 409)
        self.assertEqual(self._count_executions(), 1)


if __name__ == "__main__":
    unittest.main()
