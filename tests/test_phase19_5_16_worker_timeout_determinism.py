"""Phase 19.5.16: worker counters must not lag the rows they describe.

The round-9 timeout test polls the execution rows and then reads
``worker.stats()``. The old worker wrote the final row first and incremented
its in-memory counter afterwards, so a reader could see ``succeeded`` on the
row and still read 0 from the counter. These tests pin the contract: the
outcome counts are read from the rows.

Real SQLite files, real lifecycle functions, no mock of the timeout logic.

Run:
    CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest tests.test_phase19_5_16_worker_timeout_determinism -v
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import unittest

from chaosmind.collab.db import Database
from chaosmind.collab.execution_lifecycle import (
    create_execution,
    record_failure,
    record_success,
    record_unknown,
)
from chaosmind.collab.execution_worker import ExecutionWorker, WorkerConfig
from chaosmind.collab.service import PlatformService


class WorkerCounterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="p19-5-16w-")
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "platform.db")
        self.svc = PlatformService(
            db_path=self.db_path,
            storage_dir=os.path.join(self.tmp.name, "uploads"))
        reg = self.svc.register("counter", "counter@example.com", "password123")
        self.actor_id = reg["user"]["id"]
        self.project = self.svc.create_project(
            self.actor_id, "Counter Project", visibility="private")
        self._dbs = []

    def tearDown(self):
        for db in self._dbs:
            try:
                db.close()
            except Exception:
                pass
        try:
            self.svc.close()
        except Exception:
            pass

    def _db(self):
        db = Database(self.db_path)
        self._dbs.append(db)
        return db

    def _create(self, key, max_attempts=3):
        row = create_execution(
            self.svc.db, project_reference=self.project["id"],
            actor_id=self.actor_id, domain="software_debugging",
            request={}, idempotency_key=key, max_attempts=max_attempts)
        return row["id"]

    def _worker(self, config=None, runner=None, db=None):
        return ExecutionWorker(
            db or self._db(),
            config=config or WorkerConfig(
                threads=1, poll_interval=0.02, job_timeout=5.0,
                stale_seconds=60.0, heartbeat_interval=0.05),
            runner=runner)

    def _row(self, eid):
        with self.svc.db.transaction() as conn:
            found = conn.execute(
                "SELECT * FROM workflow_executions WHERE id = ?", (eid,)).fetchone()
            return dict(found) if found is not None else None

    def test_01_a_claimed_row_counts_as_succeeded_once_its_row_says_so(self):
        db = self._db()
        worker = self._worker(db=db)
        eid = self._create("count-succeeded")
        # The worker's own claim step, then the real lifecycle write.
        self.assertEqual(worker._claim_next(), eid)
        self.assertEqual(worker.stats()["succeeded"], 0)
        record_success(db, eid, {"workflow_id": "wf-count"})
        self.assertEqual(self._row(eid)["status"], "succeeded")
        # The row is final, so the count must already be 1. The old worker
        # incremented its counter after the row write and returned 0 here.
        self.assertEqual(worker.stats()["succeeded"], 1)
        self.assertEqual(worker.stats()["failed"], 0)
        self.assertEqual(worker.stats()["timed_out"], 0)

    def test_02_a_timeout_row_counts_as_timed_out(self):
        db = self._db()
        worker = self._worker(db=db)
        eid = self._create("count-timeout")
        self.assertEqual(worker._claim_next(), eid)
        record_failure(db, eid, TimeoutError("limit"), failure_code="timeout")
        self.assertEqual(self._row(eid)["failure_code"], "timeout")
        stats = worker.stats()
        self.assertEqual(stats["timed_out"], 1)
        self.assertEqual(stats["failed"], 0)
        self.assertEqual(stats["succeeded"], 0)
        self.assertEqual(stats["claimed"], 1)

    def test_03_a_plain_failure_is_not_counted_as_timeout(self):
        db = self._db()
        worker = self._worker(db=db)
        eid = self._create("count-failed")
        self.assertEqual(worker._claim_next(), eid)
        record_failure(db, eid, KeyError("bad request"))
        row = self._row(eid)
        self.assertEqual(row["status"], "failed")
        self.assertNotEqual(row["failure_code"], "timeout")
        stats = worker.stats()
        self.assertEqual(stats["failed"], 1)
        self.assertEqual(stats["timed_out"], 0)

    def test_04_an_unknown_row_is_not_counted_as_failed(self):
        db = self._db()
        worker = self._worker(db=db)
        eid = self._create("count-unknown")
        self.assertEqual(worker._claim_next(), eid)
        record_unknown(db, eid, "worker lost")
        self.assertEqual(self._row(eid)["status"], "unknown")
        stats = worker.stats()
        self.assertEqual(stats["failed"], 0)
        self.assertEqual(stats["succeeded"], 0)
        self.assertEqual(stats["timed_out"], 0)
        self.assertEqual(stats["claimed"], 1)

    def test_05_a_poll_never_sees_a_final_row_before_the_count(self):
        """The real loop: a poll of the rows must agree with stats() each time."""
        ids = [self._create("count-poll-%d" % i) for i in range(6)]
        worker = self._worker(
            config=WorkerConfig(threads=1, poll_interval=0.01, job_timeout=5.0,
                                stale_seconds=60.0, heartbeat_interval=0.05))
        worker.start()
        try:
            deadline = time.time() + 15.0
            seen = 0
            while time.time() < deadline:
                rows = [self._row(eid) for eid in ids]
                terminal = [r for r in rows if r["status"] in ("succeeded", "failed")]
                stats = worker.stats()
                self.assertGreaterEqual(
                    stats["succeeded"] + stats["failed"] + stats["timed_out"],
                    len(terminal),
                    "stats lag behind the rows: stats=%s rows=%s" % (
                        stats, [r["status"] for r in rows]))
                seen = max(seen, len(terminal))
                if seen == len(ids):
                    break
        finally:
            worker.stop()
        self.assertEqual(seen, len(ids))

    def test_06_two_workers_count_only_their_own_rows(self):
        ids = [self._create("count-two-%d" % i) for i in range(4)]

        def runner(ctx):
            return {"workflow_id": "wf-two-%s" % ctx["request"].get("seed"),
                    "validation": {"status": "validated"},
                    "problem_name": "two"}

        first = self._worker(
            config=WorkerConfig(threads=1, poll_interval=0.01, job_timeout=5.0,
                                stale_seconds=60.0, heartbeat_interval=0.05),
            runner=runner)
        second = self._worker(
            config=WorkerConfig(threads=1, poll_interval=0.01, job_timeout=5.0,
                                stale_seconds=60.0, heartbeat_interval=0.05),
            runner=runner)
        threads = [threading.Thread(target=first.run_once),
                   threading.Thread(target=second.run_once)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(set(first.claimed_ids) & set(second.claimed_ids), set())
        self.assertEqual(set(first.claimed_ids) | set(second.claimed_ids), set(ids))
        self.assertEqual(first.stats()["succeeded"], len(first.claimed_ids))
        self.assertEqual(second.stats()["succeeded"], len(second.claimed_ids))
        for eid in ids:
            self.assertEqual(self._row(eid)["status"], "succeeded")


if __name__ == "__main__":
    unittest.main()
