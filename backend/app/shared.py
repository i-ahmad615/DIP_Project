"""Small values that all copies of the server can see, for a limited time.

Online, several copies of the server run at the same time, each with its own memory. They
share these values through the Runtime Cache of Vercel. It is fast, and it does not use up
the saves of the accounts. But it can forget a value, and on your own computer there is
none. So nothing may fail without it, and everything lasting belongs into a database.
"""

from __future__ import annotations

import http.client
import json
import logging
import re
import secrets
import ssl
import threading
import time
from collections.abc import Mapping
from typing import Any
from urllib.parse import quote

# Tells this copy of the server apart from the others.
COPY = secrets.token_hex(4)

# Only computers of Vercel. Otherwise somebody could send the header of a request that makes
# this server work with values from elsewhere.
HOSTS = (".vercel.com", ".vercel-infra.com")

PAUSE_AFTER_FAILURE = 30  # seconds
TIMEOUT = 2

log = logging.getLogger(__name__)

# The computer, the path, and the headers. Vercel sends them along with every request.
_access: tuple[str, str, dict[str, str]] | None = None
_connections = threading.local()
_failed = float("-inf")
_certificates: ssl.SSLContext | None = None
_checked = False


def use(headers: Mapping[str, str]) -> None:
    """Remember where the cache is. Only called online, where Vercel sets these headers."""
    global _access
    host = headers.get("x-vercel-sc-host", "")
    try:
        extra = json.loads(headers.get("x-vercel-sc-headers", ""))
    except ValueError:
        return
    if not isinstance(extra, dict):
        return
    if not re.fullmatch(r"[a-z0-9.-]+", host) or not host.endswith(HOSTS):
        log.warning("This is not a cache of Vercel: %s", ascii(host[:100]))
        return
    path = f"{headers.get('x-vercel-sc-basepath', '')}/v1/suspense-cache/"
    client = {
        "x-vercel-internal-sc-client-origin": "RUNTIME_CACHE",
        "x-vercel-internal-sc-client-name": "RUNTIME_CACHE",
    }
    _access = host, path, {str(name): str(value) for name, value in extra.items()} | client


def is_there() -> bool:
    return _access is not None and time.monotonic() - _failed > PAUSE_AFTER_FAILURE


def _connect(host: str) -> http.client.HTTPSConnection:
    global _certificates
    _certificates = _certificates or ssl.create_default_context()
    return http.client.HTTPSConnection(host, timeout=TIMEOUT, context=_certificates)


def _ask(method: str, key: str, body: bytes | None = None, extra: dict | None = None):
    """Status, headers, and content of the answer, or None when there is no cache."""
    global _failed
    if not is_there():
        return None
    host, path, headers = _access
    for again in True, False:
        connection = getattr(_connections, "open", None)
        if connection is None or connection.host != host.partition(":")[0]:
            connection = _connections.open = _connect(host)
        try:
            address = path + quote(key, safe="")
            connection.request(method, address, body, headers | (extra or {}))
            answer = connection.getresponse()
            return answer.status, answer.headers, answer.read()
        except (OSError, http.client.HTTPException) as error:
            # A connection that was not used for a while can be closed.
            connection.close()
            _connections.open = None
            if not again:
                _failed = time.monotonic()
                log.warning("The shared values cannot be reached: %s", type(error).__name__)
    return None


def get(key: str) -> Any:
    """The value, or None when there is none."""
    answer = _ask("GET", key)
    if answer and answer[0] not in (200, 404):
        log.warning("A shared value could not be read: %s", answer[0])
    if answer is None or answer[0] != 200:
        return None
    if answer[1].get("x-vercel-cache-state", "fresh").lower() != "fresh":
        return None
    try:
        return json.loads(answer[2])
    except ValueError:
        return None


def put(key: str, value: Any, seconds: float) -> bool:
    """Keep a value for so many seconds. Returns whether that worked."""
    body = json.dumps(value).encode()
    answer = _ask("POST", key, body, {"x-vercel-revalidate": str(max(1, round(seconds)))})
    if answer and answer[0] != 200:
        log.warning("A shared value was not accepted: %s", answer[0])
    return answer is not None and answer[0] == 200


def check() -> None:
    """Once after the start, find out whether sharing works. If not, the log says so."""
    global _checked
    if _checked:
        return
    _checked = True
    key = f"check-{COPY}"
    if not put(key, COPY, 60) or get(key) != COPY:
        log.warning("Values cannot be shared. Every copy of the server counts on its own.")
