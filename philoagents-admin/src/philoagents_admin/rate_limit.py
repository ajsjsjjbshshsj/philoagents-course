"""Fixed-window in-process rate limiter for admin login and API routes."""

from __future__ import annotations

import time
from collections import OrderedDict
from threading import Lock


class RateLimiter:
    def __init__(self, max_keys: int = 4096) -> None:
        self._max_keys = max_keys
        self._lock = Lock()
        self._buckets: OrderedDict[str, list[float]] = OrderedDict()

    def allow(self, key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            stamps = self._buckets.get(key)
            if stamps is None:
                # Prune stale keys opportunistically.
                stale = [
                    k for k, v in self._buckets.items() if not v or v[-1] <= cutoff
                ]
                for k in stale:
                    del self._buckets[k]
                while len(self._buckets) >= self._max_keys:
                    self._buckets.popitem(last=False)
                stamps = []
                self._buckets[key] = stamps
            else:
                self._buckets.move_to_end(key)
            while stamps and stamps[0] <= cutoff:
                stamps.pop(0)
            if len(stamps) >= limit:
                return False, max(1, int(stamps[0] - cutoff) + 1)
            stamps.append(now)
            return True, 0
