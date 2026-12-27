"""Bounded in-memory TTL cache for aggregate query results."""

from __future__ import annotations

import time
from collections import OrderedDict
from threading import Lock
from typing import Any, Callable


class TTLCache:
    def __init__(self, ttl_seconds: int = 300, max_entries: int = 128) -> None:
        self._ttl = ttl_seconds
        self._max = max_entries
        self._lock = Lock()
        self._items: OrderedDict[tuple, tuple[float, Any]] = OrderedDict()

    def get_or_compute(self, key: tuple, fn: Callable[[], Any]) -> tuple[Any, bool]:
        if self._ttl <= 0:
            return fn(), False
        now = time.monotonic()
        with self._lock:
            hit = self._items.get(key)
            if hit is not None and hit[0] > now:
                self._items.move_to_end(key)
                return hit[1], True
        value = fn()
        with self._lock:
            self._items[key] = (time.monotonic() + self._ttl, value)
            self._items.move_to_end(key)
            while len(self._items) > self._max:
                self._items.popitem(last=False)
        return value, False

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
