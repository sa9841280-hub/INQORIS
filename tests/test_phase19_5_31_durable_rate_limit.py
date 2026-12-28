"""Phase 19.5.31 durable cross-process SQLite HTTP rate limiter tests (Round 64)."""
from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.db import Database
from chaosmind.collab.rate_limit import SQLiteRateLimiter
from chaosmind.collab.service import PlatformService


class DurableRateLimitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(
            prefix="p19-5-31-ratelimit-", ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "platform.db")

    def test_01_limit_enforced_across_two_independent_connections(self):
        now = [1_700_000_000.0]
        db_a = Database(self.db_path)
        db_b = Database(self.db_path)
        self.addCleanup(db_a.close)
        self.addCleanup(db_b.close)
        self.assertEqual(db_a.schema_version(), 36)

        limiter_a = SQLiteRateLimiter(db_a, limit=3, window_seconds=60.0,
                                      clock=lambda: now[0])
        limiter_b = SQLiteRateLimiter(db_b, limit=3, window_seconds=60.0,
                                      clock=lambda: now[0])

        # Alternate between two independent DB connections sharing one file.
        self.assertTrue(limiter_a.allow("ip1:GET:/api/v1/health"))
        self.assertTrue(limiter_b.allow("ip1:GET:/api/v1/health"))
        self.assertTrue(limiter_a.allow("ip1:GET:/api/v1/health"))
        # 4th request from worker B must be blocked even though worker B saw only 1.
        self.assertFalse(limiter_b.allow("ip1:GET:/api/v1/health"))
        self.assertFalse(limiter_a.allow("ip1:GET:/api/v1/health"))

        # Schema stays at 32.
        self.assertEqual(db_b.schema_version(), 36)

    def test_02_window_resets_and_expired_rows_are_swept_without_touching_live(self):
        now = [1_700_000_000.0]
        db = Database(self.db_path)
        self.addCleanup(db.close)
        limiter = SQLiteRateLimiter(db, limit=2, window_seconds=60.0,
                                    clock=lambda: now[0])

        self.assertTrue(limiter.allow("old-client"))
        self.assertTrue(limiter.allow("old-client"))
        self.assertFalse(limiter.allow("old-client"))

        # Add a newer live bucket midway through the window.
        now[0] += 30.0
        self.assertTrue(limiter.allow("live-client"))

        # Advance past old-client's expiry (60s) but before live-client's (90s).
        now[0] += 31.0  # t = 61
        self.assertTrue(limiter.allow("old-client"))

        rows = {
            r["bucket_key"]: r["count"]
            for r in db.conn.execute(
                "SELECT bucket_key, count FROM http_rate_limit_buckets"
            ).fetchall()
        }
        self.assertEqual(rows.get("old-client"), 1)
        self.assertEqual(rows.get("live-client"), 1)

        # Advance past everything and trigger a sweep with a new key.
        now[0] += 100.0
        self.assertTrue(limiter.allow("fresh-client"))
        keys = [
            r["bucket_key"]
            for r in db.conn.execute(
                "SELECT bucket_key FROM http_rate_limit_buckets"
            ).fetchall()
        ]
        self.assertEqual(keys, ["fresh-client"])

    def test_03_blocked_http_request_keeps_429_status_and_headers(self):
        now = [1_700_000_000.0]
        svc = PlatformService(
            db_path=self.db_path,
            storage_dir=os.path.join(self.tmp.name, "uploads"),
        )
        self.addCleanup(svc.close)
        limiter = SQLiteRateLimiter(svc.db, limit=1, window_seconds=60.0,
                                    clock=lambda: now[0])
        api = PlatformAPI(svc, rate_limiter=limiter)

        st1, _h1, _b1 = api.dispatch("GET", "/api/v1/health",
                                     client_ip="127.0.0.1")
        self.assertEqual(st1, 200)

        st2, h2, b2 = api.dispatch("GET", "/api/v1/health",
                                   client_ip="127.0.0.1")
        self.assertEqual(st2, 429)
        self.assertEqual(h2.get("Content-Type"), "application/json; charset=utf-8")
        self.assertEqual(h2.get("X-Inqoris-API-Version"), "v1")
        self.assertEqual(h2.get("Cache-Control"), "no-store")
        payload = json.loads(b2)
        self.assertEqual(payload["error"]["code"], "rate_limited")
        self.assertEqual(payload["error"]["message"], "too many requests")

    def test_04_hard_row_bound_holds_and_never_evicts_live_buckets(self):
        now = [1_700_000_000.0]
        db = Database(self.db_path)
        self.addCleanup(db.close)
        limiter = SQLiteRateLimiter(db, limit=2, window_seconds=60.0,
                                    max_buckets=3, clock=lambda: now[0])

        self.assertTrue(limiter.allow("k1"))
        self.assertTrue(limiter.allow("k2"))
        self.assertTrue(limiter.allow("k3"))
        # Flood of distinct new keys cannot grow table past max_buckets or evict k1..k3.
        for i in range(10):
            self.assertFalse(limiter.allow(f"flood-{i}"))
        count = db.conn.execute(
            "SELECT COUNT(*) FROM http_rate_limit_buckets"
        ).fetchone()[0]
        self.assertEqual(count, 3)
        live_keys = {
            r["bucket_key"]
            for r in db.conn.execute(
                "SELECT bucket_key FROM http_rate_limit_buckets"
            ).fetchall()
        }
        self.assertEqual(live_keys, {"k1", "k2", "k3"})
        # Existing live key still increments and enforces its limit.
        self.assertTrue(limiter.allow("k1"))
        self.assertFalse(limiter.allow("k1"))

        # After expiry, sweep clears old rows and new keys are allowed again.
        now[0] += 61.0
        self.assertTrue(limiter.allow("after-expiry"))

    def test_05_database_error_fails_closed_and_fallback_throttles(self):
        # On sqlite3.Error, deny the request and keep an in-memory counter so
        # a database outage still throttles by source.
        db = Database(self.db_path)
        self.addCleanup(db.close)
        limiter = SQLiteRateLimiter(db, limit=1, window_seconds=60.0)
        with patch.object(
            limiter, "_check_and_increment",
            side_effect=sqlite3.OperationalError("database is locked"),
        ):
            with self.assertLogs("chaosmind.rate_limit", level="WARNING") as logs:
                self.assertFalse(limiter.allow("ip:GET:/api/v1/health"))
            self.assertTrue(any("OperationalError" in line for line in logs.output))
            self.assertFalse(any("ip:GET" in line for line in logs.output))
            # Fallback still blocks after the window limit.
            self.assertFalse(limiter.allow("ip:GET:/api/v1/health"))


if __name__ == "__main__":
    unittest.main()
