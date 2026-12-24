"""Phase 19.5.3 background execution worker tests.

Run:
    CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest tests.test_phase19_5_3_execution_worker -v
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import unittest

from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.db import Database
from chaosmind.collab.execution_worker import ExecutionWorker, WorkerConfig
from chaosmind.collab.service import PlatformService


class ExecutionWorkerTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="p19-5-3w-")
        self.db_path = os.path.join(self.tmp.name, "platform.db")
        self.storage_dir = os.path.join(self.tmp.name, "uploads")
        self.svc = PlatformService(db_path=self.db_path, storage_dir=self.storage_dir)
        reg = self.svc.register("user", "admin@example.com", "password123")
        self.actor_id = reg["user"]["id"]
        self.token = reg["token"]
        self.api = PlatformAPI(self.svc)
        self.project = self.svc.create_project(
            self.actor_id, "Worker Project", visibility="private")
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

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _create(self, key, request=None, domain="software_debugging", max_attempts=3):
        payload = {
            "domain": domain,
            "request": {} if request is None else request,
            "idempotency_key": key,
            "max_attempts": max_attempts,
        }
        status, _, body = self.api.dispatch(
            "POST",
            "/api/projects/{}/executions".format(self.project_id),
            headers={"Authorization": "Bearer " + self.token,
                     "Content-Type": "application/json"},
            body=json.dumps(payload).encode("utf-8"))
        self.assertEqual(status, 201, body)
        return json.loads(body.decode("utf-8"))["id"]

    def _make_worker(self, config=None, runner=None):
        db = Database(self.db_path)
        self._extra_dbs.append(db)
        return ExecutionWorker(db, config=config, runner=runner)

    def _row(self, eid):
        with self.svc.db.transaction() as conn:
            found = conn.execute(
                "SELECT * FROM workflow_executions WHERE id = ?", (eid,)).fetchone()
            return dict(found) if found is not None else None

    def _count_queued(self):
        with self.svc.db.transaction() as conn:
            return conn.execute(
                "SELECT COUNT(*) AS n FROM workflow_executions WHERE status = 'queued'"
            ).fetchone()["n"]

    def _count_running(self):
        with self.svc.db.transaction() as conn:
            return conn.execute(
                "SELECT COUNT(*) AS n FROM workflow_executions WHERE status = 'running'"
            ).fetchone()["n"]

    def _count_problem_workflows(self, workflow_id=None):
        with self.svc.db.transaction() as conn:
            if workflow_id is None:
                return conn.execute(
                    "SELECT COUNT(*) AS n FROM problem_workflows").fetchone()["n"]
            return conn.execute(
                "SELECT COUNT(*) AS n FROM problem_workflows WHERE id = ?",
                (workflow_id,)).fetchone()["n"]

    def _set_created_at(self, eid, iso):
        with self.svc.db.immediate_transaction() as conn:
            conn.execute(
                "UPDATE workflow_executions SET created_at = ?, updated_at = ? WHERE id = ?",
                (iso, iso, eid))
            conn.commit()

    def _wait_for(self, predicate, timeout=5.0, message="timed out waiting for condition"):
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                if predicate():
                    return
            except Exception:
                pass
            time.sleep(0.02)
        self.fail(message)


class ExecutionWorkerTests(ExecutionWorkerTestBase):
    def test_01_once_drains_three_real_runs(self):
        ids = [self._create("w1-%d" % i, request={}) for i in range(3)]
        worker = self._make_worker(WorkerConfig(
            threads=1, poll_interval=0.02, job_timeout=10.0,
            stale_seconds=60.0, heartbeat_interval=0.05))
        stats = worker.run_once()
        self.assertEqual(stats["claimed"], 3)
        self.assertEqual(stats["succeeded"], 3)
        for eid in ids:
            row = self._row(eid)
            self.assertEqual(row["status"], "succeeded")
            self.assertIsNotNone(row["workflow_id"])
            self.assertEqual(self._count_problem_workflows(row["workflow_id"]), 1)
        self.assertEqual(self._count_queued(), 0)

    def test_02_two_threads_bounded_parallelism(self):
        ids = [self._create("w2-%d" % i, request={"seed": i + 1}) for i in range(4)]
        active = 0
        peak = 0
        lock = threading.Lock()

        # Runner injected through the worker constructor seam: API path and lifecycle
        # stay real; only the job body is a test function (slow job for parallelism).
        def slow_runner(ctx):
            nonlocal active, peak
            with lock:
                active += 1
                if active > peak:
                    peak = active
            time.sleep(0.2)
            with lock:
                active -= 1
            return {"workflow_id": "wf-slow-%s" % ctx["request"].get("seed"),
                    "validation": {"status": "validated"},
                    "problem_name": "slow"}

        worker = self._make_worker(WorkerConfig(
            threads=2, poll_interval=0.02, job_timeout=10.0,
            stale_seconds=60.0, heartbeat_interval=0.05), runner=slow_runner)
        stats = worker.run_once()
        self.assertEqual(stats["succeeded"], 4)
        # peak concurrency measured: 2 (at least 2 in parallel, never more than the limit)
        self.assertEqual(peak, 2)
        for eid in ids:
            self.assertEqual(self._row(eid)["status"], "succeeded")

    def test_03_two_workers_same_db_disjoint_claims(self):
        ids = [self._create("w3-%d" % i, request={"seed": i + 1}) for i in range(6)]

        # Runner injected through the constructor seam: slow job to force a real claim race.
        def slow_runner(ctx):
            time.sleep(0.08)
            return {"workflow_id": "wf-race-%s" % ctx["request"].get("seed"),
                    "validation": {"status": "validated"},
                    "problem_name": "race"}

        w1 = self._make_worker(WorkerConfig(
            threads=1, poll_interval=0.01, job_timeout=10.0,
            stale_seconds=60.0, heartbeat_interval=0.05), runner=slow_runner)
        w2 = self._make_worker(WorkerConfig(
            threads=1, poll_interval=0.01, job_timeout=10.0,
            stale_seconds=60.0, heartbeat_interval=0.05), runner=slow_runner)
        t1 = threading.Thread(target=w1.run_once)
        t2 = threading.Thread(target=w2.run_once)
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        claimed1 = w1.claimed_ids
        claimed2 = w2.claimed_ids
        self.assertEqual(len(set(claimed1) & set(claimed2)), 0)
        self.assertEqual(set(claimed1) | set(claimed2), set(ids))
        self.assertEqual(sorted(claimed1 + claimed2), sorted(ids))
        for eid in ids:
            self.assertEqual(self._row(eid)["status"], "succeeded")
        self.assertEqual(self._count_problem_workflows(), 6)

    def test_04_timeout_marks_failed_and_next_job_runs(self):
        e_timeout = self._create("w4-timeout", request={"seed": 1})
        e_ok = self._create("w4-ok", request={"seed": 2})
        # Make the oldest-first order deterministic (created_at has second resolution).
        self._set_created_at(e_timeout, "2026-01-01T00:00:00Z")
        self._set_created_at(e_ok, "2026-01-01T00:00:01Z")
        release = threading.Event()

        # Runner injected through the constructor seam: first job sleeps past the limit,
        # the next job runs fast.
        def runner(ctx):
            if ctx["request"].get("seed") == 1:
                release.wait(timeout=2.0)
                return {"workflow_id": "wf-late",
                        "validation": {"status": "validated"},
                        "problem_name": "late"}
            return {"workflow_id": "wf-ok",
                    "validation": {"status": "validated"},
                    "problem_name": "ok"}

        worker = self._make_worker(WorkerConfig(
            threads=1, poll_interval=0.02, job_timeout=0.15,
            stale_seconds=60.0, heartbeat_interval=0.05), runner=runner)
        worker.start()
        try:
            self._wait_for(lambda: (
                self._row(e_timeout)["status"] == "failed"
                and self._row(e_ok)["status"] == "succeeded"))
            self.assertTrue(worker.is_alive())
            row = self._row(e_timeout)
            self.assertEqual(row["status"], "failed")
            self.assertEqual(row["failure_code"], "timeout")
            error = json.loads(row["error_json"])
            self.assertEqual(error["type"], "TimeoutError")
            self.assertIn("time limit", error["message"])
            self.assertEqual(self._row(e_ok)["status"], "succeeded")
            stats = worker.stats()
            self.assertEqual(stats["timed_out"], 1)
            self.assertEqual(stats["succeeded"], 1)
            # Release the late runner thread and prove it cannot overwrite the timeout.
            release.set()
            time.sleep(0.3)
            self.assertEqual(self._row(e_timeout)["status"], "failed")
            self.assertEqual(self._row(e_timeout)["failure_code"], "timeout")
        finally:
            release.set()
            worker.stop()

    def test_05_stop_while_job_running_leaves_no_running_row(self):
        eid = self._create("w5", request={"seed": 5})

        # Runner injected through the constructor seam: slow but successful job.
        def runner(ctx):
            time.sleep(0.4)
            return {"workflow_id": "wf-stop",
                    "validation": {"status": "validated"},
                    "problem_name": "stop"}

        worker = self._make_worker(WorkerConfig(
            threads=1, poll_interval=0.02, job_timeout=5.0,
            stale_seconds=60.0, heartbeat_interval=0.05), runner=runner)
        worker.start()
        try:
            self._wait_for(lambda: self._row(eid)["status"] == "running")
            worker.stop()
            self.assertFalse(worker.is_alive())
            self.assertEqual(self._count_running(), 0)
            row = self._row(eid)
            self.assertIn(row["status"], ("succeeded", "failed"))
            self.assertIsNotNone(row["finished_at"])
        finally:
            worker.request_stop()

    def test_06_restart_recovery_marks_stale_running_unknown_no_rerun(self):
        eid = self._create("w6", request={})
        old = "2000-01-01T00:00:00Z"
        with self.svc.db.immediate_transaction() as conn:
            conn.execute(
                "UPDATE workflow_executions SET status = 'running', started_at = ?, "
                "heartbeat_at = ?, finished_at = NULL WHERE id = ?",
                (old, old, eid))
            conn.commit()
        worker = self._make_worker(WorkerConfig(
            threads=1, poll_interval=0.02, job_timeout=5.0,
            stale_seconds=60.0, heartbeat_interval=0.05))
        stats = worker.run_once()
        self.assertEqual(stats["recovered"], 1)
        self.assertEqual(stats["claimed"], 0)
        self.assertEqual(worker.claimed_ids, [])
        row = self._row(eid)
        self.assertEqual(row["status"], "unknown")
        self.assertEqual(json.loads(row["error_json"])["reason"], "stale heartbeat")
        self.assertIsNone(row["result_json"])
        self.assertEqual(row["attempt_count"], 0)
        self.assertEqual(self._count_problem_workflows(), 0)
        # A second drain must not retry the unknown row automatically.
        stats2 = worker.run_once()
        self.assertEqual(stats2["claimed"], 0)
        self.assertEqual(self._row(eid)["status"], "unknown")

    def test_07_worker_ignores_non_queued_rows(self):
        ids = {}
        for status in ("failed", "unknown", "succeeded", "cancelled"):
            eid = self._create("w7-" + status, request={})
            with self.svc.db.immediate_transaction() as conn:
                conn.execute(
                    "UPDATE workflow_executions SET status = ? WHERE id = ?",
                    (status, eid))
                conn.commit()
            ids[status] = eid
        before = {status: self._row(eid) for status, eid in ids.items()}
        worker = self._make_worker(WorkerConfig(
            threads=2, poll_interval=0.02, job_timeout=5.0,
            stale_seconds=60.0, heartbeat_interval=0.05))
        stats = worker.run_once()
        self.assertEqual(stats["claimed"], 0)
        self.assertEqual(stats["succeeded"], 0)
        self.assertEqual(stats["failed"], 0)
        self.assertEqual(stats["timed_out"], 0)
        self.assertEqual(stats["skipped"], 0)
        for status, eid in ids.items():
            after = self._row(eid)
            self.assertEqual(after, before[status])
            self.assertEqual(after["status"], status)

    def test_08_failed_job_stays_failed_no_automatic_retry(self):
        eid = self._create("w8", request={"seed": 8})

        # Runner injected through the constructor seam: failing job body only.
        def failing_runner(ctx):
            raise ValueError("worker job failure")

        worker = self._make_worker(WorkerConfig(
            threads=1, poll_interval=0.02, job_timeout=5.0,
            stale_seconds=60.0, heartbeat_interval=0.05), runner=failing_runner)
        stats = worker.run_once()
        self.assertEqual(stats["claimed"], 1)
        self.assertEqual(stats["failed"], 1)
        row = self._row(eid)
        self.assertEqual(row["status"], "failed")
        self.assertEqual(row["attempt_count"], 0)
        self.assertIsNotNone(row["failure_code"])
        self.assertEqual(json.loads(row["error_json"])["type"], "ValueError")
        self.assertIsNone(row["result_json"])
        self.assertEqual(self._count_problem_workflows(), 0)
        snapshot = row
        # A second drain makes no new claim and leaves the failed row unchanged.
        stats2 = worker.run_once()
        self.assertEqual(stats2["claimed"], 1)
        self.assertEqual(self._row(eid), snapshot)
        self.assertEqual(self._row(eid)["attempt_count"], 0)


if __name__ == "__main__":
    unittest.main()
