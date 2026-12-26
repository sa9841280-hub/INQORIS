"""Bounded, thread-safe, in-memory token-bucket rate limiter."""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from typing import Callable, Optional, Tuple


DEFAULT_MAX_BUCKETS = 10_000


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
