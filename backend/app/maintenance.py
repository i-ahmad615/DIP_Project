"""Closing the site for a while. Only administrators can use it during that time.

The switch is kept with the accounts, because it has to last. The other copies of the server
would only see it there after some minutes, so they are told through their shared memory.
"""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable

from . import shared

TEXT = "The site is under maintenance. Only administrators can use it right now."

# Seconds until a copy of the server looks again.
AGAIN = 10
# Longer than a copy of the accounts can be old, see USUAL_AGE in accounts.py.
SHARED_FOR = 15 * 60
# Previews have accounts of their own, and must not close the real site.
KEY = f"maintenance-{os.environ.get('VERCEL_ENV', 'local')}"


class Closed(Exception):
    """Somebody who is not an administrator wants something while the site is closed."""


class Maintenance:
    def __init__(self, stored: Callable[[], bool]):
        self._stored = stored
        self._on = False
        self._looked = float("-inf")
        self._lock = threading.Lock()

    def is_on(self) -> bool:
        with self._lock:
            if time.monotonic() - self._looked >= AGAIN:
                told = shared.get(KEY)
                self._on = told == "on" if told else self._stored()
                self._looked = time.monotonic()
            return self._on

    def tell(self, on: bool) -> None:
        """Everybody has to know that it was switched."""
        shared.put(KEY, "on" if on else "off", SHARED_FOR)
        with self._lock:
            self._on, self._looked = on, time.monotonic()
