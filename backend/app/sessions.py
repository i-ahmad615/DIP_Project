"""How long somebody stays logged in, and which sessions were ended before that."""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

from . import shared

if TYPE_CHECKING:
    from .accounts import User


def _minutes() -> int:
    """After so many minutes without any use, a session ends."""
    try:
        return min(max(int(os.environ.get("SESSION_MINUTES", "")), 5), 24 * 60)
    except ValueError:
        return 60


IDLE = _minutes() * 60
# After this time, everybody has to log in again, also those who are still busy.
LONGEST = 8 * 60 * 60
# The interface tells the server at most this often that the page is still used. Until
# then the server does not know, so it waits that much longer than the interface.
REPORT = 5 * 60


@dataclass(frozen=True)
class Session:
    id: str
    user: User
    started: int
    # When the person was last known to use the page.
    used: int

    def is_over(self) -> bool:
        return is_over(self.started, self.used)

    def ends(self) -> int:
        """When it is over in any case."""
        return self.started + LONGEST


def is_over(started: int, used: int) -> bool:
    now = time.time()
    return now > used + IDLE + REPORT or now > started + LONGEST


class Ended:
    """Sessions that were left by logging out, although their cookie would still be good."""

    # Seconds until the other copies of the server are asked about a session again.
    AGAIN = 20

    def __init__(self) -> None:
        self._ended: dict[str, float] = {}
        self._asked: dict[str, float] = {}
        self._lock = threading.Lock()

    def add(self, session: Session) -> None:
        with self._lock:
            now = time.time()
            self._ended = {key: end for key, end in self._ended.items() if end > now}
            self._ended[session.id] = session.ends()
        shared.put(f"ended-{session.id}", True, session.ends() - now)

    def __contains__(self, session_id: str) -> bool:
        now = time.time()
        with self._lock:
            if session_id in self._ended:
                return True
            if not shared.is_there() or now - self._asked.get(session_id, 0) < self.AGAIN:
                return False
            if len(self._asked) > 5_000:
                self._asked.clear()
            self._asked[session_id] = now
        if not shared.get(f"ended-{session_id}"):
            return False
        with self._lock:
            self._ended[session_id] = now + LONGEST
        return True
