"""Small values that all copies of the server can see, for a limited time.

Online, several copies of the server run at the same time, each with its own memory. They
share these values through the Runtime Cache of Vercel. It is fast, and it does not use up
the saves of the accounts. But it can forget a value, and on your own computer there is
none. So nothing may fail without it, and everything lasting belongs into a database.
"""

from __future__ import annotations

import logging
import os
import secrets
import time
from collections.abc import Callable
from typing import Any

# Tells this copy of the server apart from the others.
COPY = secrets.token_hex(4)

SLOW = 2  # seconds
PAUSE = 30  # seconds

log = logging.getLogger(__name__)

_cache: Any = None
_paused_at = float("-inf")
_checked = False


def start() -> None:
    """Connect to the cache. Only called online."""
    global _cache
    # The package would collect how it is used and keep all of that in memory.
    os.environ["VERCEL_TELEMETRY_DISABLED"] = "1"
    # And it would write a line into the log for every value.
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    try:
        from vercel.cache import RuntimeCache
    except ImportError as error:
        log.warning("Values cannot be shared: %s", error)
    else:
        # Strict, because otherwise it would silently use the memory of this copy only.
        _cache = RuntimeCache(strict=True)


def is_there() -> bool:
    return _cache is not None and time.monotonic() - _paused_at > PAUSE


def _ask(question: Callable[[Any], Any]) -> Any:
    """What the cache answers, or None when it cannot be reached."""
    global _paused_at
    if not is_there():
        return None
    started = time.monotonic()
    problem = None
    try:
        return question(_cache)
    except Exception as error:  # Nothing may fail without the cache, whatever happens to it.
        problem = type(error).__name__
    finally:
        if problem or time.monotonic() - started > SLOW:
            # Waiting for it again and again would slow down everything.
            _paused_at = time.monotonic()
            log.warning("The shared values cannot be reached: %s", problem or "too slow")
    return None


def get(key: str) -> Any:
    """The value, or None when there is none."""
    return _ask(lambda cache: cache.get(key))


def put(key: str, value: Any, seconds: float) -> None:
    """Keep a value for so many seconds. It can get lost, so read it again to be sure."""
    _ask(lambda cache: cache.set(key, value, {"ttl": max(1, round(seconds))}))


def check() -> None:
    """Once after the start, find out whether sharing works. If not, the log says so."""
    global _checked
    if _checked:
        return
    _checked = True
    key = f"check-{COPY}"
    put(key, COPY, 60)
    if get(key) != COPY:
        log.warning("Values cannot be shared. Every copy of the server counts on its own.")
