"""Rate limiters: durable SQLite-backed store (server default) and in-memory token bucket."""

from __future__ import annotations

import logging
import sqlite3
import threading
import time
from collections import OrderedDict
from typing import Any, Callable, Optional, Tuple


DEFAULT_MAX_BUCKETS = 10_000
DEFAULT_REQUESTS_PER_MINUTE = 120
DEFAULT_WINDOW_SECONDS = 60.0
RATE_LIMIT_LOGGER = logging.getLogger("chaosmind.rate_limit")


def _ensure_rate_limit_table(conn: Any) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS http_rate_limit_buckets ("
        "bucket_key TEXT PRIMARY KEY, "
        "window_start REAL NOT NULL, "
        "count INTEGER NOT NULL, "
        "expires_at REAL NOT NULL)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_http_rate_limit_expires "
        "ON http_rate_limit_buckets(expires_at)"
    )


class SQLiteRateLimiter:
    """Cross-process fixed-window rate limiter backed by SQLite.

    Uses a self-bootstrapping ``http_rate_limit_buckets`` table (no schema
    version bump; schema stays ``32``) with wall-clock ``time.time()`` window
    bounds so independent worker processes sharing the same SQLite database
    agree atomically.

    Atomicity & bounds:
    - Each ``allow(key)`` runs inside ``db.immediate_transaction()``
      (``BEGIN IMMEDIATE``) so two processes cannot both pass the final slot.
      Verified across both two independent connections in one process
      (``test_phase19_5_31_durable_rate_limit``) and two real OS child processes
      sharing one SQLite file (``test_phase19_5_32_rate_limit_os_processes``).
    - Expired rows (``expires_at <= now``) are deleted on write; live buckets
      are never evicted by the sweep.
    - If the table is already at ``max_buckets`` live rows and a brand-new key
      arrives, the new key is denied (``False`` -> HTTP ``429``) instead of
      evicting a live bucket or growing without bound.
    - On ``sqlite3.Error``, logs a warning (class name only) and **fails closed**
      (returns ``False``), using a small in-memory counter so a database outage
      still throttles by source.
    """

    def __init__(
        self,
        db: Any,
        requests_per_minute: int = DEFAULT_REQUESTS_PER_MINUTE,
        window_seconds: float = DEFAULT_WINDOW_SECONDS,
        max_buckets: int = DEFAULT_MAX_BUCKETS,
        limit: Optional[int] = None,
        clock: Callable[[], float] = time.time,
    ):
        if requests_per_minute <= 0:
            raise ValueError("requests_per_minute must be positive")
        if window_seconds <= 0:
            raise ValueError("window_seconds must be positive")
        if max_buckets < 1:
            raise ValueError("max_buckets must be at least 1")
        if limit is None:
            resolved_limit = max(
                1, int(round(requests_per_minute * (float(window_seconds) / 60.0)))
            )
        else:
            if limit < 1:
                raise ValueError("limit must be at least 1")
            resolved_limit = int(limit)
        self.db = db
        self.limit = resolved_limit
        self.window_seconds = float(window_seconds)
        self.max_buckets = int(max_buckets)
        self._clock = clock
        self._table_ready = False
        self._fallback_lock = threading.Lock()
        self._fallback_buckets = {}

    def _sweep_expired(self, conn: Any, now: float) -> int:
        cur = conn.execute(
            "DELETE FROM http_rate_limit_buckets WHERE expires_at <= ?",
            (now,),
        )
        return int(cur.rowcount or 0)

    def _check_and_increment(self, conn: Any, key: str, now: float) -> bool:
        if not self._table_ready:
            _ensure_rate_limit_table(conn)
            self._table_ready = True
        self._sweep_expired(conn, now)
        expires_at = now + self.window_seconds
        existing = conn.execute(
            "SELECT 1 FROM http_rate_limit_buckets WHERE bucket_key = ?",
            (key,),
        ).fetchone()
        if existing is None:
            live_count = int(
                conn.execute(
                    "SELECT COUNT(*) FROM http_rate_limit_buckets"
                ).fetchone()[0]
            )
            if live_count >= self.max_buckets:
                return False
        row = conn.execute(
            "INSERT INTO http_rate_limit_buckets "
            "(bucket_key, window_start, count, expires_at) "
            "VALUES (?, ?, 1, ?) "
            "ON CONFLICT(bucket_key) DO UPDATE SET "
            "window_start = CASE "
            "  WHEN http_rate_limit_buckets.expires_at <= excluded.window_start "
            "  THEN excluded.window_start "
            "  ELSE http_rate_limit_buckets.window_start END, "
            "count = CASE "
            "  WHEN http_rate_limit_buckets.expires_at <= excluded.window_start "
            "  THEN 1 "
            "  ELSE http_rate_limit_buckets.count + 1 END, "
            "expires_at = CASE "
            "  WHEN http_rate_limit_buckets.expires_at <= excluded.window_start "
            "  THEN excluded.expires_at "
            "  ELSE http_rate_limit_buckets.expires_at END "
            "RETURNING count",
            (key, now, expires_at),
        ).fetchone()
        new_count = int(row[0]) if row is not None else 1
        return new_count <= self.limit

    def _fallback_allow(self, key: str, now: float) -> bool:
        with self._fallback_lock:
            entry = self._fallback_buckets.get(key)
            if entry is None or now >= entry[0] + self.window_seconds:
                entry = (now, 0)
            window_start, count = entry
            count += 1
            self._fallback_buckets[key] = (window_start, count)
            if len(self._fallback_buckets) > self.max_buckets:
                oldest = next(iter(self._fallback_buckets))
                if oldest != key:
                    del self._fallback_buckets[oldest]
            return count <= self.limit

    def allow(self, key: str) -> bool:
        now = float(self._clock())
        try:
            with self.db.immediate_transaction() as conn:
                return self._check_and_increment(conn, str(key), now)
        except sqlite3.Error as exc:
            RATE_LIMIT_LOGGER.warning(
                "http rate limit store error: %s", type(exc).__name__)
            self._fallback_allow(str(key), now)
            return False


class RateLimiter:
    """Per-process token-bucket rate limiter with bounded memory.

    Thread-safety guarantee: one lock guards every read, refill, eviction, and
    write on ``_buckets``. No I/O or slow work happens while the lock is held.

    Eviction rules:
    - Buckets are stored in an ``OrderedDict`` ordered by last-seen timestamp
      (oldest at the front, most recently used at the back).
    - On each ``allow()`` call, idle buckets at the front whose age is at least
      ``idle_seconds`` (default: the longer of 60 seconds and the full refill
      time ``burst / rate``) are dropped in amortized O(1) time.
    - Before inserting a new key when already at ``max_buckets``, the oldest
      bucket at the front is evicted so ``len(_buckets)`` never exceeds
      ``max_buckets``.

    Scope: strictly in-memory and per-process. It is not shared across worker
    processes or hosts; a shared rate-limit backend remains an open owner
    decision.
    """

    def __init__(
        self,
        requests_per_minute: int = 120,
        burst: int = 30,
        max_buckets: int = DEFAULT_MAX_BUCKETS,
        idle_seconds: Optional[float] = None,
        clock: Callable[[], float] = time.monotonic,
    ):
        if requests_per_minute <= 0:
            raise ValueError("requests_per_minute must be positive")
        if burst < 1:
            raise ValueError("burst must be at least 1")
        if max_buckets < 1:
            raise ValueError("max_buckets must be at least 1")
        self.rate = requests_per_minute / 60.0
        self.burst = burst
        self.max_buckets = max_buckets
        default_idle = max(60.0, float(burst) / self.rate)
        if idle_seconds is None:
            self.idle_seconds = default_idle
        else:
            if idle_seconds <= 0:
                raise ValueError("idle_seconds must be positive")
            self.idle_seconds = float(idle_seconds)
        self._clock = clock
        self._buckets: OrderedDict[str, Tuple[float, float]] = OrderedDict()
        self._lock = threading.Lock()

    def _evict_idle_locked(self, now: float) -> None:
        cutoff = now - self.idle_seconds
        while self._buckets:
            _key, (_tokens, last) = next(iter(self._buckets.items()))
            if last <= cutoff:
                self._buckets.popitem(last=False)
            else:
                break

    def allow(self, key: str) -> bool:
        with self._lock:
            now = self._clock()
            self._evict_idle_locked(now)
            existing = self._buckets.get(key)
            if existing is None:
                tokens = float(self.burst)
            else:
                tokens, last = existing
                elapsed = max(0.0, now - last)
                tokens = min(self.burst, tokens + elapsed * self.rate)
            if tokens >= 1:
                tokens -= 1
                allowed = True
            else:
                allowed = False
            if existing is None:
                while len(self._buckets) >= self.max_buckets:
                    self._buckets.popitem(last=False)
            self._buckets[key] = (tokens, now)
            self._buckets.move_to_end(key)
            return allowed
