"""Sign-in with one password for the whole class.

The password is set in the environment variable ``ACCESS_PASSWORD``. Without it,
everybody can sign in with just a name. Names stay in the browser.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import time

COOKIE = "session"
LIFETIME = 7 * 24 * 60 * 60

# These answer before sign-in. They also wake the server up for the first image.
OPEN_PATHS = {"/api/session", "/api/limits"}


def password() -> str:
    return os.environ.get("ACCESS_PASSWORD", "")


def is_password(value: str) -> bool:
    return hmac.compare_digest(value.encode(), password().encode())


def _sign(expires: str) -> str:
    # Changing the password also ends every session that was started with it.
    key = hashlib.sha256(f"session:{password()}".encode()).digest()
    return hmac.new(key, expires.encode(), hashlib.sha256).hexdigest()


def new_token() -> str:
    expires = str(int(time.time()) + LIFETIME)
    return f"{expires}.{_sign(expires)}"


def is_signed_in(token: str | None) -> bool:
    if not password():
        return True
    expires, _, signature = (token or "").partition(".")
    if not hmac.compare_digest(signature.encode(), _sign(expires).encode()):
        return False
    return int(expires) > time.time()


def needs_sign_in(path: str, token: str | None) -> bool:
    protected = path.startswith("/api/") and path not in OPEN_PATHS
    return protected and not is_signed_in(token)
