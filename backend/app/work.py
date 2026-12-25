"""Keeps the server within its memory, and shares its computing time fairly."""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from .limits import Limit

MEGABYTE = 1024 * 1024

# Who the server is working for. Empty when it is used without accounts.
person: ContextVar[str] = ContextVar("person", default="")


class TooMuch(Exception):
    """Work that cannot be done now. The message is for the user."""

    def __init__(self, message: str, status: int):
        super().__init__(message)
        self.status = status


class Room:
    """Lets work begin only while there is enough memory for it. The rest waits its turn."""

    PATIENCE = 25  # seconds

    def __init__(self, most: int):
        self._most = most
        self._taken = 0
        self._changed = threading.Condition()

    @contextmanager
    def take(self, size: int) -> Iterator[None]:
        size = min(size, self._most)
        with self._changed:
            fits = self._changed.wait_for(
                lambda: self._taken + size <= self._most, self.PATIENCE
            )
            if not fits:
                raise TooMuch("The server is busy. Try again in a moment.", 503)
            self._taken += size
        try:
            yield
        finally:
            with self._changed:
                self._taken -= size
                self._changed.notify_all()


class Workshop:
    # Seconds of computing for each person. Applying a technique to a photo takes a tenth
    # of a second, so a lesson needs a small part of this. The free plan of Vercel has four
    # hours a month for everybody, and it stops the site when they are used up.
    AT_ONCE, PERIOD = 120, 10 * 60
    A_DAY = 15 * 60

    def __init__(self, memory: int):
        self._room = Room(memory)
        self._used = (
            Limit("work", self.AT_ONCE, self.PERIOD, share_every=20),
            Limit("work-day", self.A_DAY, 24 * 60 * 60, share_every=60),
        )

    @contextmanager
    def working(self, size: int) -> Iterator[None]:
        """Around everything that takes long. ``size`` is the memory it needs at most."""
        who = person.get()
        now, today = (who and limit.reached(who) for limit in self._used)
        if today:
            raise TooMuch("You have used all of your computing time for today.", 429)
        if now:
            text = "You have used a lot of computing time. Wait a few minutes and try again."
            raise TooMuch(text, 429)
        started = time.thread_time()
        try:
            with self._room.take(size):
                yield
        finally:
            if who:
                for limit in self._used:
                    limit.add(who, time.thread_time() - started)
