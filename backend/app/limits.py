"""Counts how often something happened lately, to slow down guessing and misuse."""

from __future__ import annotations

import threading
import time
from collections.abc import Hashable


class Limit:
    """At most ``most`` times within ``seconds``, counted for every key on its own."""

    def __init__(self, most: int, seconds: float):
        self._most = most
        self._seconds = seconds
        self._times: dict[Hashable, list[float]] = {}
        self._lock = threading.Lock()

    def _recent(self, key: Hashable) -> list[float]:
        start = time.monotonic() - self._seconds
        times = [moment for moment in self._times.pop(key, []) if moment > start]
        if times:
            self._times[key] = times
        return times

    def _add(self, key: Hashable) -> None:
        if len(self._times) > 10_000:
            self._times.clear()
        self._times.setdefault(key, []).append(time.monotonic())

    def reached(self, key: Hashable) -> bool:
        with self._lock:
            return len(self._recent(key)) >= self._most

    def count(self, key: Hashable) -> None:
        with self._lock:
            self._add(key)

    def take(self, key: Hashable) -> bool:
        """Count this time, or return False when the limit is reached."""
        with self._lock:
            if len(self._recent(key)) >= self._most:
                return False
            self._add(key)
            return True
