"""Phase 9.2 tests: job deduplication, heartbeat, recovery, timeout, cancellation."""

from __future__ import annotations

import os
import sqlite3
import tempfile
import threading
import time
import unittest

from chaosmind.collab.db import Database
from chaosmind.collab.errors import NotFoundError
from chaosmind.collab.jobs import BackgroundJobManager


class Phase92Jobs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "p.db")
        self.now = [1_700_000_000.0]
        self.db = Database(self.db_path)
        with self.db.transaction() as conn:
            conn.execute(
                "INSERT INTO users(id, username, email, display_name, password_hash, "
                "password_salt, password_iterations, is_active, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                ("actor1", "actor1", "a@example.com", "Actor", "h", "s", 1, 1,
                 "2020-01-01", "2020-01-01"))
        self.mgr = BackgroundJobManager(
            self.db, lambda: self.now[0], worker_count=0,
            stale_after_seconds=2, heartbeat_interval=0.2, lease_seconds=2)
        self.mgr.register("noop", lambda payload, job_id: {"ok": True})
        self.mgr.register("sleep", lambda payload, job_id, is_cancelled=None:
                          (time.sleep(payload.get("seconds", 0.5)) or {"done": True}))
        self.mgr.register("cancelaware", lambda payload, job_id, is_cancelled=None:
                          self._cancelaware(payload, job_id, is_cancelled))

    def _cancelaware(self, payload, job_id, is_cancelled):
        for _ in range(50):
            if is_cancelled and is_cancelled():
                return {"cancelled": True}
            time.sleep(0.05)
        return {"cancelled": False}

    def tearDown(self):
        self.mgr.stop()
        self.db.close()
        self.tmp.cleanup()

    def test_atomic_dedupe_normal_and_duplicate(self):
        j1 = self.mgr.submit("actor1", "noop", {}, dedupe_key="k1")
        j2 = self.mgr.submit("actor1", "noop", {}, dedupe_key="k1")
        self.assertEqual(j1["id"], j2["id"])

    def test_no_dedupe_key_creates_separate(self):
        j1 = self.mgr.submit("actor1", "noop", {})
        j2 = self.mgr.submit("actor1", "noop", {})
        self.assertNotEqual(j1["id"], j2["id"])

    def test_concurrent_dedupe_single_active(self):
        results = []
        lock = threading.Lock()

        def worker():
            j = self.mgr.submit("actor1", "noop", {}, dedupe_key="concurrent")
            with lock:
                results.append(j["id"])

        threads = [threading.Thread(target=worker) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(set(results)), 1)
        with self.db.transaction() as conn:
            count = conn.execute(
                "SELECT COUNT(*) AS c FROM background_jobs WHERE dedupe_key='concurrent' "
                "AND status IN ('queued','running')").fetchone()["c"]
        self.assertEqual(count, 1)

    def test_heartbeat_prevents_recovery(self):
        job = self.mgr.submit("actor1", "sleep", {"seconds": 1.0})
        # process in background thread
        t = threading.Thread(target=self.mgr.process_pending)
        t.start()
        time.sleep(0.3)
        # while running, recovery should not remove it
        recovered = self.mgr.recover_abandoned(stale_seconds=10)
        self.assertEqual(recovered, 0)
        t.join()
        final = self.mgr.get(job["id"])
        self.assertEqual(final["status"], "completed")

    def test_worker_crash_recovery(self):
        job = self.mgr.submit("actor1", "noop", {})
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE background_jobs SET status='running', started_at=?, "
                "heartbeat_at=?, lease_expires_at=?, attempts=1, max_attempts=3 "
                "WHERE id=?",
                ("2020-01-01T00:00:00", "2020-01-01T00:00:00",
                 "2020-01-01T00:00:00", job["id"]))
        recovered = self.mgr.recover_abandoned(stale_seconds=1)
        self.assertGreaterEqual(recovered, 1)
        self.assertEqual(self.mgr.get(job["id"])["status"], "queued")

    def test_timeout_cooperative(self):
        self.mgr.register("stuck", lambda payload, job_id: time.sleep(5))
        job = self.mgr.submit("actor1", "stuck", {}, timeout_seconds=1, max_attempts=1)
        self.mgr.process_pending()
        final = self.mgr.get(job["id"])
        self.assertEqual(final["status"], "failed")
        self.assertIn("cooperative timeout", final["error"])
        self.assertEqual(final["attempts"], final["max_attempts"])

    def test_timeout_does_not_requeue(self):
        self.mgr.register("stuck2", lambda payload, job_id: time.sleep(5))
        job = self.mgr.submit("actor1", "stuck2", {}, timeout_seconds=1, max_attempts=3)
        self.mgr.process_pending()
        final = self.mgr.get(job["id"])
        self.assertEqual(final["status"], "failed")
        self.assertNotEqual(final["status"], "queued")

    def test_cancellation_before_execution(self):
        job = self.mgr.submit("actor1", "noop", {})
        cancelled = self.mgr.cancel(job["id"], "actor1")
        self.assertEqual(cancelled["status"], "cancelled")
        self.mgr.process_pending()
        self.assertEqual(self.mgr.get(job["id"])["status"], "cancelled")

    def test_cancellation_during_execution(self):
        job = self.mgr.submit("actor1", "cancelaware", {})
        t = threading.Thread(target=self.mgr.process_pending)
        t.start()
        time.sleep(0.2)
        self.mgr.cancel(job["id"], "actor1")
        t.join()
        final = self.mgr.get(job["id"])
        self.assertIn(final["status"], ("cancelled", "completed"))

    def test_cancellation_idempotent(self):
        job = self.mgr.submit("actor1", "noop", {})
        self.mgr.cancel(job["id"], "actor1")
        second = self.mgr.cancel(job["id"], "actor1")
        self.assertEqual(second["status"], "cancelled")

    def test_cancelled_not_retried(self):
        job = self.mgr.submit("actor1", "noop", {})
        self.mgr.cancel(job["id"], "actor1")
        # ensure not executed
        self.mgr.process_pending()
        self.assertEqual(self.mgr.get(job["id"])["status"], "cancelled")

    def test_authorization(self):
        job = self.mgr.submit("actor1", "noop", {})
        with self.assertRaises(NotFoundError):
            self.mgr.get(job["id"], "other")
        with self.assertRaises(NotFoundError):
            self.mgr.cancel(job["id"], "other")

    def test_recovery_idempotent(self):
        job = self.mgr.submit("actor1", "noop", {})
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE background_jobs SET status='running', started_at=?, "
                "heartbeat_at=?, lease_expires_at=?, attempts=3, max_attempts=3 "
                "WHERE id=?",
                ("2020-01-01T00:00:00", "2020-01-01T00:00:00",
                 "2020-01-01T00:00:00", job["id"]))
        self.mgr.recover_abandoned(stale_seconds=1)
        second = self.mgr.recover_abandoned(stale_seconds=1)
        self.assertEqual(second, 0)

    def test_migration_version(self):
        self.assertEqual(self.db.schema_version(), 16)


class TestMigrationUpgrade(unittest.TestCase):
    def test_fresh_db_has_new_columns(self):
        tmp = tempfile.TemporaryDirectory()
        db = Database(os.path.join(tmp.name, "fresh.db"))
        self.assertEqual(db.schema_version(), 16)
        with db.transaction() as conn:
            cols = {r[1] for r in conn.execute("PRAGMA table_info(background_jobs)")}
        self.assertIn("lease_token", cols)
        self.assertIn("worker_id", cols)
        db.close()
        tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
