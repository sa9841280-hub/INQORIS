"""Simple in-memory rate limiter for API protection."""

from __future__ import annotations

import threading
import time
from typing import Dict, Tuple


class RateLimiter:
    def __init__(self, requests_per_minute: int = 120, burst: int = 30):
        self.rate = requests_per_minute / 60.0
        self.burst = burst
        self._buckets: Dict[str, Tuple[float, float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.time()
        with self._lock:
            tokens, last = self._buckets.get(key, (float(self.burst), now))
            elapsed = now - last
            tokens = min(self.burst, tokens + elapsed * self.rate)
            if tokens >= 1:
                tokens -= 1
                self._buckets[key] = (tokens, now)
                return True
            self._buckets[key] = (tokens, now)
            return False
