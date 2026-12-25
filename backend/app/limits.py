"""Counts how often something happened lately, to slow down guessing and misuse."""

from __future__ import annotations

import hashlib
import math
import threading
import time

from . import shared

Key = str | tuple[str, ...]


class Limit:
    """At most ``most`` within ``seconds``, counted for every key on its own.

    Time is cut into periods of that length. What was counted in the last period still
    counts for the part of it that is less than ``seconds`` ago. Every copy of the server
    counts on its own, tells the others, and adds what they have counted.
    """

    def __init__(self, name: str, most: float, seconds: float, share_every: float = 0):
        self._name = name
        self._most = most
        self._seconds = seconds
        self._share_every = share_every
        self._own: dict[tuple[Key, int], float] = {}
        self._others: dict[Key, dict[int, float]] = {}
        self._shared: dict[Key, float] = {}
        self._clean_up_at = 10_000
        self._lock = threading.Lock()

    def _period(self) -> int:
        return int(time.time() // self._seconds)

    def _weigh(self, now: float, last: float) -> float:
        left = 1 - time.time() % self._seconds / self._seconds
        return now + math.ceil(last * left)

    def _add(self, key: Key, amount: float) -> None:
        period = self._period()
        if len(self._own) >= self._clean_up_at:
            self._own = {k: v for k, v in self._own.items() if k[1] >= period - 1}
            self._others.clear()
            self._shared.clear()
            self._clean_up_at = max(10_000, 2 * len(self._own))
        self._own[key, period] = max(0, self._own.get((key, period), 0) + amount)

    def _used(self, key: Key) -> float:
        period, others = self._period(), self._others.get(key, {})
        now, last = (
            self._own.get((key, p), 0) + others.get(p, 0) for p in (period, period - 1)
        )
        return self._weigh(now, last)

    def _share(self, key: Key) -> None:
        """Tell the other copies what this one has counted, and learn what they have."""
        now = time.monotonic()
        if not shared.is_there() or now - self._shared.get(key, -math.inf) < self._share_every:
            return
        self._shared[key] = now
        # Hashed, because a key can be the email address of a person.
        digest = hashlib.sha256(repr(key).encode(errors="replace")).hexdigest()[:32]
        address = f"limit-{self._name}-{digest}"
        period, others, counts = self._period(), {}, []
        for copy, p, amount in shared.get(address) or []:
            if copy != shared.COPY and p >= period - 1:
                others[p] = others.get(p, 0) + amount
                counts.append([copy, p, amount])
        with self._lock:
            self._others[key] = others
            for p in period - 1, period:
                if amount := self._own.get((key, p)):
                    counts.append([shared.COPY, p, amount])
        shared.put(address, counts, 2 * self._seconds)

    def reached(self, key: Key) -> bool:
        with self._lock:
            return self._used(key) >= self._most

    def add(self, key: Key, amount: float) -> None:
        with self._lock:
            self._add(key, amount)
        self._share(key)

    def take(self, key: Key) -> bool:
        """Count this time, or return False when the limit is reached.

        It is counted first, so that many requests at the same time do not get through.
        """
        with self._lock:
            if self._used(key) >= self._most:
                return False
            self._add(key, 1)
        self._share(key)
        with self._lock:
            return self._used(key) <= self._most

    def give_back(self, key: Key) -> None:
        self.add(key, -1)
