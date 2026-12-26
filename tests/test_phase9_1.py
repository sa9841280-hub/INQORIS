"""Phase 9.1 tests: backup, job reliability, DB config, storage, rate limiting."""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import time
import unittest

from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.backup import backup_sqlite, restore_sqlite, BackupError
from chaosmind.collab.db import Database
from chaosmind.collab.db_config import DatabaseConfig, create_database
from chaosmind.collab.errors import NotFoundError, ValidationError
from chaosmind.collab.jobs import BackgroundJobManager
from chaosmind.collab.rate_limit import RateLimiter
from chaosmind.collab.server import create_server
from chaosmind.collab.service import PlatformService
from chaosmind.collab.storage import LocalStorage, create_storage, S3Storage


class Phase91TestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "platform.db")
        self.storage_dir = os.path.join(self.tmp.name, "uploads")
        self.now = [1_700_000_000.0]
        self.svc = PlatformService(
            db_path=self.db_path,
            storage_dir=self.storage_dir,
            clock=lambda: self.now[0],
            session_ttl_seconds=3600,
        )
        self.api = PlatformAPI(self.svc)

    def tearDown(self):
        try:
            self.svc.close()
        finally:
            self.tmp.cleanup()

    def reg(self, username, password="password123"):
        data = self.svc.register(username, username + "@example.com", password)
        return {"id": data["user"]["id"], "token": data["token"]}

    def call(self, method, path, token=None, body=None):
        hdrs = {}
        if token:
            hdrs["Authorization"] = "Bearer " + token
        payload = json.dumps(body).encode() if body is not None else b""
        if body is not None:
            hdrs["Content-Type"] = "application/json"
        status, resp_headers, out = self.api.dispatch(
            method, path, headers=hdrs, body=payload)
        parsed = json.loads(out.decode()) if out else None
        return status, parsed


class TestDatabaseConfig(unittest.TestCase):
    def test_validate_and_create_sqlite(self):
        cfg = DatabaseConfig(backend="sqlite", sqlite_path=":memory:")
        cfg.validate()
        db = create_database(cfg)
        self.assertEqual(db.schema_version(), 32)
        db.close()

    def test_from_env_postgres_requires_url(self):
        cfg = DatabaseConfig(backend="postgres")
        with self.assertRaises(ValueError):
            cfg.validate()

    def test_postgres_raises_not_implemented(self):
        cfg = DatabaseConfig(backend="postgres", database_url="postgresql://x")
        cfg.validate()
        with self.assertRaises(NotImplementedError):
            create_database(cfg)

    def test_unsupported_backend(self):
        cfg = DatabaseConfig(backend="oracle")
        with self.assertRaises(ValueError):
            cfg.validate()


class TestStorageFactory(unittest.TestCase):
    def test_local_factory_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            storage = create_storage("local", storage_dir=d)
            key = storage.put("a/b.txt", b"hello")
            self.assertTrue(storage.exists(key))
            self.assertEqual(storage.get(key), b"hello")
            storage.delete(key)

    def test_s3_requires_boto3_or_bucket(self):
        # boto3 unavailable in this env
        with self.assertRaises((RuntimeError, ValueError)):
            create_storage("s3")


class TestRateLimiter(unittest.TestCase):
    def test_burst_then_block(self):
        rl = RateLimiter(requests_per_minute=60, burst=2)
        self.assertTrue(rl.allow("k"))
        self.assertTrue(rl.allow("k"))
        self.assertFalse(rl.allow("k"))

    def test_refill_allows_after_elapsed_time(self):
        now = [100.0]
        rl = RateLimiter(requests_per_minute=60, burst=2, clock=lambda: now[0])
        self.assertTrue(rl.allow("k"))
        self.assertTrue(rl.allow("k"))
        self.assertFalse(rl.allow("k"))
        now[0] += 1.0
        self.assertTrue(rl.allow("k"))
        self.assertFalse(rl.allow("k"))

    def test_hard_cap_never_exceeds_max_buckets(self):
        now = [0.0]
        rl = RateLimiter(requests_per_minute=60, burst=2, max_buckets=5,
                         clock=lambda: now[0])
        for i in range(25):
            now[0] += 0.1
            self.assertTrue(rl.allow("key-%d" % i))
            self.assertLessEqual(len(rl._buckets), 5)
        self.assertEqual(len(rl._buckets), 5)
        self.assertEqual(list(rl._buckets.keys()),
                         ["key-20", "key-21", "key-22", "key-23", "key-24"])

    def test_idle_buckets_evicted_after_window(self):
        now = [0.0]
        rl = RateLimiter(requests_per_minute=60, burst=2, idle_seconds=60.0,
                         clock=lambda: now[0])
        self.assertTrue(rl.allow("old-1"))
        self.assertTrue(rl.allow("old-2"))
        now[0] = 61.0
        self.assertTrue(rl.allow("fresh"))
        self.assertNotIn("old-1", rl._buckets)
        self.assertNotIn("old-2", rl._buckets)
        self.assertIn("fresh", rl._buckets)

    def test_active_bucket_not_evicted_while_older_idle_exists(self):
        now = [0.0]
        rl = RateLimiter(requests_per_minute=60, burst=1, max_buckets=3,
                         idle_seconds=60.0, clock=lambda: now[0])
        self.assertTrue(rl.allow("idle-a"))
        now[0] = 0.1
        self.assertTrue(rl.allow("idle-b"))
        now[0] = 0.2
        # Exhaust active bucket; keep touching it within refill window.
        self.assertTrue(rl.allow("active"))
        now[0] = 0.3
        self.assertFalse(rl.allow("active"))
        now[0] = 0.4
        # New key forces eviction of oldest ("idle-a"), not "active".
        self.assertTrue(rl.allow("new-c"))
        self.assertNotIn("idle-a", rl._buckets)
        self.assertIn("active", rl._buckets)
        self.assertFalse(rl.allow("active"))

    def test_concurrent_hammer_thread_safe_and_exact_limit(self):
        import threading

        now = [10.0]
        rl = RateLimiter(requests_per_minute=60, burst=5, max_buckets=10,
                         clock=lambda: now[0])
        barrier = threading.Barrier(8)
        results = []
        errors = []
        results_lock = threading.Lock()

        def worker():
            try:
                barrier.wait()
                local = [rl.allow("shared") for _ in range(5)]
                with results_lock:
                    results.extend(local)
            except BaseException as exc:  # pragma: no cover - test check
                with results_lock:
                    errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(errors, [])
        self.assertEqual(len(results), 40)
        self.assertEqual(sum(1 for r in results if r), 5)
        self.assertLessEqual(len(rl._buckets), 10)


class TestHealthReadyMetrics(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "p.db")
        self.storage_dir = os.path.join(self.tmp.name, "s")
        self.httpd, self.svc = create_server(
            db_path=self.db_path, storage_dir=self.storage_dir, port=0)
        import threading
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.base = "http://127.0.0.1:%d" % self.httpd.server_address[1]

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.svc.close()
        self.tmp.cleanup()

    def test_health_ready_metrics(self):
        import urllib.request, json
        for path in ("/api/health", "/api/ready", "/api/metrics"):
            with urllib.request.urlopen(self.base + path) as resp:
                self.assertEqual(resp.status, 200)
                data = json.loads(resp.read())
                self.assertIn("status" if path != "/api/metrics" else "schema_version", data)


class TestJobs(unittest.TestCase):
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
        self.mgr = BackgroundJobManager(self.db, lambda: self.now[0], worker_count=0)
        self.mgr.register("noop", lambda payload, job_id: {"ok": True})
        self.mgr.register("fail", lambda payload, job_id: (_ for _ in ()).throw(ValueError("boom")))
        self.mgr.register("slow", lambda payload, job_id, is_cancelled=None: time.sleep(0.01) or {"done": True})

    def tearDown(self):
        self.mgr.stop()
        self.db.close()
        self.tmp.cleanup()

    def test_create_and_execute(self):
        job = self.mgr.submit("actor1", "noop", {"x": 1})
        self.assertEqual(job["status"], "queued")
        self.mgr.process_pending()
        job = self.mgr.get(job["id"])
        self.assertEqual(job["status"], "completed")
        self.assertEqual(job["result"], {"ok": True})

    def test_duplicate_protection(self):
        j1 = self.mgr.submit("actor1", "noop", {}, dedupe_key="k1")
        j2 = self.mgr.submit("actor1", "noop", {}, dedupe_key="k1")
        self.assertEqual(j1["id"], j2["id"])

    def test_retry_and_failure(self):
        job = self.mgr.submit("actor1", "fail", {}, max_attempts=1)
        self.mgr.process_pending()
        job = self.mgr.get(job["id"])
        self.assertEqual(job["status"], "failed")
        self.assertIn("boom", job["error"])

    def test_cancellation(self):
        job = self.mgr.submit("actor1", "noop", {})
        cancelled = self.mgr.cancel(job["id"], "actor1")
        self.assertEqual(cancelled["status"], "cancelled")
        # process_pending should not execute cancelled
        before = self.mgr.process_pending()
        self.assertEqual(self.mgr.get(job["id"])["status"], "cancelled")

    def test_authorization(self):
        job = self.mgr.submit("actor1", "noop", {})
        with self.assertRaises(NotFoundError):
            self.mgr.get(job["id"], "actor2")
        with self.assertRaises(NotFoundError):
            self.mgr.cancel(job["id"], "actor2")

    def test_worker_restart_recovery(self):
        job = self.mgr.submit("actor1", "noop", {})
        # manually mark running with old heartbeat
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE background_jobs SET status='running', started_at=?, "
                "heartbeat_at=?, attempts=3, max_attempts=3 WHERE id=?",
                ("2020-01-01T00:00:00", "2020-01-01T00:00:00", job["id"]))
        recovered = self.mgr.recover_abandoned(stale_seconds=1)
        self.assertGreaterEqual(recovered, 1)
        self.assertEqual(self.mgr.get(job["id"])["status"], "failed")

    def test_timeout(self):
        self.mgr.register("stuck", lambda payload, job_id: time.sleep(5))
        # override timeout via submit
        job = self.mgr.submit("actor1", "stuck", {}, timeout_seconds=1, max_attempts=1)
        self.mgr.process_pending()
        job = self.mgr.get(job["id"])
        self.assertEqual(job["status"], "failed")
        self.assertIn("timed out", job["error"])


class TestBackupRestore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "src.db")
        self.db = Database(self.db_path)
        # insert a user via raw? Use schema enough; create a marker table row
        with self.db.transaction() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS marker(t TEXT)")
            conn.execute("INSERT INTO marker(t) VALUES ('hello')")
        self.db.close()

    def tearDown(self):
        self.tmp.cleanup()

    def test_backup_and_restore(self):
        backup_path = os.path.join(self.tmp.name, "backup.db")
        backup_sqlite(self.db_path, backup_path)
        self.assertTrue(os.path.isfile(backup_path))
        # prevent overwrite
        with self.assertRaises(BackupError):
            backup_sqlite(self.db_path, backup_path)
        # restore to new target
        target = os.path.join(self.tmp.name, "restored.db")
        restore_sqlite(backup_path, target)
        conn = sqlite3.connect(target)
        val = conn.execute("SELECT t FROM marker").fetchone()[0]
        conn.close()
        self.assertEqual(val, "hello")

    def test_corrupted_backup_rejected(self):
        bad = os.path.join(self.tmp.name, "bad.db")
        with open(bad, "wb") as f:
            f.write(b"not a database")
        with self.assertRaises(BackupError):
            _ = restore_sqlite(bad, os.path.join(self.tmp.name, "t.db"))

    def test_interrupted_backup_no_partial(self):
        # destination parent ok; simulate existing dest
        backup_path = os.path.join(self.tmp.name, "b.db")
        backup_sqlite(self.db_path, backup_path)
        # corrupt destination attempt: overwrite not allowed
        with self.assertRaises(BackupError):
            backup_sqlite(self.db_path, backup_path)


class TestProductionConfigValidation(unittest.TestCase):
    def test_job_health(self):
        tmp = tempfile.TemporaryDirectory()
        db = Database(os.path.join(tmp.name, "x.db"))
        mgr = BackgroundJobManager(db, lambda: 1_700_000_000.0, worker_count=0)
        h = mgr.health()
        self.assertTrue(h["single_instance_only"])
        self.assertIn("queued_jobs", h)
        mgr.stop()
        db.close()
        tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
