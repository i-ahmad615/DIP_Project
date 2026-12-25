"""Accounts: who can sign in, and who can manage the others.

The first account is called "admin". Its password comes from the environment
variable ``ADMIN_PASSWORD``. Administrators add all other accounts on the page
"Users". Passwords are stored as salted hashes, so nobody can read them.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import threading
import time
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from .database import BlobFile, LocalDatabase, OnlineDatabase

FIRST_ADMIN = "admin"
LOCAL_FILE = Path(__file__).resolve().parents[1] / "accounts.db"

LIFETIME = 7 * 24 * 60 * 60
# Seconds that a copy of the accounts may be old. A removed account can therefore
# still be used for up to ten minutes on another copy of the server. The free plan
# allows 10,000 reads of the online file a month, and nobody can sign in after that.
USUAL_AGE = 10 * 60
RECENT_AGE = 2

USERNAME = re.compile(r"[^\W_][\w .@/+-]{1,39}")
MIN_PASSWORD = 6
MAX_PASSWORD = 200

TABLES = (
    """CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT NOT NULL,
        lookup TEXT NOT NULL UNIQUE,
        password TEXT NOT NULL,
        admin INTEGER NOT NULL,
        created TEXT NOT NULL
    )""",
    "CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT NOT NULL)",
)


class AccountError(Exception):
    """A request about accounts that cannot be done. The message is for the user."""

    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class User:
    id: int
    username: str
    admin: bool
    created: str
    password: str

    def describe(self) -> dict:
        return {
            "id": self.id,
            "username": self.username,
            "admin": self.admin,
            "created": self.created,
        }


def _clean_password(password: str) -> str:
    # The same letter can be typed in different ways on different keyboards.
    return unicodedata.normalize("NFKC", password)


def _hash(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    data = _clean_password(password).encode()
    digest = hashlib.scrypt(data, salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"{salt.hex()}:{digest.hex()}"


def _matches(password: str, stored: str) -> bool:
    salt = bytes.fromhex(stored.partition(":")[0])
    return hmac.compare_digest(_hash(password, salt), stored)


# Compared with when a username is unknown, so that the answer takes equally long.
NOBODY = _hash(secrets.token_hex())


def _tidy(username: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", username).split())


def _lookup(username: str) -> str:
    """Upper and lower case make no difference when signing in."""
    return _tidy(username).casefold()


def _check_username(username: str) -> str:
    username = _tidy(username)
    if not USERNAME.fullmatch(username):
        raise AccountError(
            "A username has 2 to 40 characters: letters, digits, spaces, and . _ - / @ +. "
            "It starts with a letter or digit."
        )
    return username


def _check_password(password: str) -> str:
    if len(password) < MIN_PASSWORD:
        raise AccountError(f"A password needs at least {MIN_PASSWORD} characters.")
    if len(password) > MAX_PASSWORD:
        raise AccountError(f"A password can have up to {MAX_PASSWORD} characters.")
    return password


def _user(row: sqlite3.Row | None) -> User | None:
    if row is None:
        return None
    return User(row["id"], row["username"], bool(row["admin"]), row["created"], row["password"])


def _by_id(connection: sqlite3.Connection, user_id: int) -> User | None:
    return _user(connection.execute("SELECT * FROM users WHERE id = ?", [user_id]).fetchone())


def _by_name(connection: sqlite3.Connection, username: str) -> User | None:
    query = "SELECT * FROM users WHERE lookup = ?"
    return _user(connection.execute(query, [_lookup(username)]).fetchone())


def _setting(connection: sqlite3.Connection, name: str) -> str | None:
    row = connection.execute("SELECT value FROM settings WHERE name = ?", [name]).fetchone()
    return row and row["value"]


def _set(connection: sqlite3.Connection, name: str, value: str) -> None:
    connection.execute("REPLACE INTO settings VALUES (?, ?)", [name, value])


def _insert(connection: sqlite3.Connection, username: str, password: str, admin: bool) -> User:
    created = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    cursor = connection.execute(
        "INSERT INTO users (username, lookup, password, admin, created) VALUES (?, ?, ?, ?, ?)",
        [username, _lookup(username), password, admin, created],
    )
    return _by_id(connection, cursor.lastrowid)


def _require_admin(connection: sqlite3.Connection, actor: User) -> None:
    """Looks again, because the rights can have changed a moment ago."""
    current = _by_id(connection, actor.id)
    if current is None or not current.admin:
        raise AccountError("Only administrators can manage users.", 403)


class Allowance:
    """Limits the reads that somebody outside can cause: a few at once, then one every
    ten minutes. Without a limit, wrong passwords could use up the reads of a month."""

    AT_ONCE = 20
    PAUSE = 10 * 60

    def __init__(self) -> None:
        self._left = float(self.AT_ONCE)
        self._counted = time.monotonic()
        self._lock = threading.Lock()

    def take(self) -> bool:
        with self._lock:
            now = time.monotonic()
            self._left = min(self.AT_ONCE, self._left + (now - self._counted) / self.PAUSE)
            self._counted = now
            if self._left < 1:
                return False
            self._left -= 1
            return True


class Accounts:
    def __init__(self, database: LocalDatabase | OnlineDatabase, admin_password: str):
        self._database = database
        self._admin_password = admin_password
        # Separate, so that failed sign-ins do not disturb those who are signed in.
        self._for_sign_in = Allowance()
        self._for_tokens = Allowance()

    def _read(self, work, max_age: float, allowance: Allowance | None = None):
        if allowance and self._database.is_older(max_age) and not allowance.take():
            max_age = USUAL_AGE
        result = self._database.read(work, max_age)
        if result is None:
            self._database.change(self._set_up)
            result = self._database.read(work, USUAL_AGE)
        return result

    def _set_up(self, connection: sqlite3.Connection) -> None:
        """Make the tables and the first account, unless they are there already."""
        for table in TABLES:
            connection.execute(table)
        if _setting(connection, "key"):
            return
        if not self._admin_password:
            raise AccountError("Accounts are not set up yet. ADMIN_PASSWORD is missing.", 503)
        _set(connection, "key", secrets.token_hex(32))
        self._reset_first_admin(connection)

    def _reset_first_admin(self, connection: sqlite3.Connection) -> User | None:
        """Give "admin" the password from ADMIN_PASSWORD, once for every new value.

        It is done only once, so that the password can be changed on the page
        "Users" as well. A new value helps when that password is forgotten.
        """
        if self._first_password_was_used(connection):
            return None
        password = _hash(self._admin_password)
        _set(connection, "first_password", password)
        connection.execute("DELETE FROM users WHERE lookup = ?", [FIRST_ADMIN])
        return _insert(connection, FIRST_ADMIN, password, True)

    def _first_password_was_used(self, connection: sqlite3.Connection) -> bool:
        used = _setting(connection, "first_password")
        return used is not None and _matches(self._admin_password, used)

    # Signing in

    def prepare(self) -> None:
        """Have the accounts at hand before somebody signs in, so that it is fast."""
        self._read(lambda connection: True, USUAL_AGE)

    def sign_in(self, username: str, password: str) -> User | None:
        if len(password) > MAX_PASSWORD:
            return None
        tried = None
        for max_age, allowance in (USUAL_AGE, None), (RECENT_AGE, self._for_sign_in):
            user = self._read(
                lambda connection: (_by_name(connection, username),), max_age, allowance
            )[0]
            stored = user.password if user else NOBODY
            if stored == tried:
                break
            if _matches(password, stored) and user:
                return user
            tried = stored
        is_first = _lookup(username) == FIRST_ADMIN and self._admin_password
        if is_first and hmac.compare_digest(password.encode(), self._admin_password.encode()):
            if not self._read(self._first_password_was_used, USUAL_AGE):
                return self._database.change(self._reset_first_admin)
        return None

    def new_token(self, user: User) -> str:
        """Signed, so that it cannot be made up, and tied to the current password."""
        key = self._read(lambda connection: _setting(connection, "key"), USUAL_AGE)
        content = f"{user.id}.{int(time.time()) + LIFETIME}.{_fingerprint(user)}"
        return f"{content}.{_sign(key, content)}"

    def user_of(self, token: str | None) -> User | None:
        content, _, signature = (token or "").rpartition(".")
        if not content:
            return None
        key = self._read(lambda connection: _setting(connection, "key"), USUAL_AGE)
        if not hmac.compare_digest(signature.encode(), _sign(key, content).encode()):
            return None
        user_id, expires, fingerprint = content.split(".")
        if int(expires) < time.time():
            return None
        # A token that is newer than this copy of the accounts can belong to a change
        # that is not in the copy yet. One second is added because tokens have no fractions.
        since_sign_in = max(0, time.time() - (int(expires) - LIFETIME) - 1)
        recent = min(RECENT_AGE, since_sign_in)
        for max_age, allowance in (USUAL_AGE, None), (recent, self._for_tokens):
            user = self._read(
                lambda connection: (_by_id(connection, int(user_id)),), max_age, allowance
            )[0]
            if user and _fingerprint(user) == fingerprint:
                return user
        return None

    # Managing users

    def all(self, actor: User) -> list[User]:
        def work(connection: sqlite3.Connection) -> list[User]:
            _require_admin(connection, actor)
            rows = connection.execute("SELECT * FROM users ORDER BY admin DESC, lookup")
            return [_user(row) for row in rows]

        return self._read(work, 0)

    def add(self, actor: User, username: str, password: str, admin: bool) -> User:
        username = _check_username(username)
        hashed = _hash(_check_password(password))

        def work(connection: sqlite3.Connection) -> User:
            _require_admin(connection, actor)
            if _by_name(connection, username):
                raise AccountError(f"There is already a user named {username}.", 409)
            return _insert(connection, username, hashed, admin)

        return self._database.change(work)

    def update(
        self, actor: User, user_id: int, password: str | None = None, admin: bool | None = None
    ) -> User:
        hashed = None if password is None else _hash(_check_password(password))

        def work(connection: sqlite3.Connection) -> User:
            _require_admin(connection, actor)
            user = _by_id(connection, user_id)
            if user is None:
                raise AccountError("This user no longer exists.", 404)
            if admin is not None and admin != user.admin:
                if user_id == actor.id:
                    raise AccountError("Another administrator has to change your role.")
                connection.execute("UPDATE users SET admin = ? WHERE id = ?", [admin, user_id])
            if hashed:
                connection.execute(
                    "UPDATE users SET password = ? WHERE id = ?", [hashed, user_id]
                )
            return _by_id(connection, user_id)

        return self._database.change(work)

    def remove(self, actor: User, user_id: int) -> None:
        def work(connection: sqlite3.Connection) -> None:
            _require_admin(connection, actor)
            # So there is always at least one administrator left.
            if user_id == actor.id:
                raise AccountError("You cannot delete your own account.")
            connection.execute("DELETE FROM users WHERE id = ?", [user_id])

        self._database.change(work)


def _sign(key: str, content: str) -> str:
    return hmac.new(bytes.fromhex(key), content.encode(), hashlib.sha256).hexdigest()


def _fingerprint(user: User) -> str:
    """Changes with the password, which ends the sessions that used the old one."""
    return hashlib.sha256(user.password.encode()).hexdigest()[:16]


class Attempts:
    """Slows down guessing. Counts failed sign-ins of the last few minutes."""

    WINDOW = 5 * 60
    PER_USER = 8
    PER_ADDRESS = 80  # A whole class can share one address.

    def __init__(self) -> None:
        self._failed: dict[tuple[str, ...], list[float]] = defaultdict(list)
        self._lock = threading.Lock()

    def _recent(self, key: tuple[str, ...]) -> int:
        start = time.monotonic() - self.WINDOW
        times = [moment for moment in self._failed.pop(key, []) if moment > start]
        if times:
            self._failed[key] = times
        return len(times)

    def check(self, address: str, username: str) -> None:
        with self._lock:
            if (
                self._recent((address, _lookup(username))) >= self.PER_USER
                or self._recent((address,)) >= self.PER_ADDRESS
            ):
                raise AccountError("Too many attempts. Wait five minutes and try again.", 429)

    def failed(self, address: str, username: str) -> None:
        with self._lock:
            if len(self._failed) > 10_000:
                self._failed.clear()
            for key in (address, _lookup(username)), (address,):
                self._failed[key].append(time.monotonic())


def from_environment() -> Accounts | None:
    """The accounts, or None when this computer is used without any."""
    password = os.environ.get("ADMIN_PASSWORD", "")
    if "VERCEL" in os.environ:
        return Accounts(OnlineDatabase(BlobFile("accounts.db")), password)
    if password or LOCAL_FILE.exists():
        return Accounts(LocalDatabase(LOCAL_FILE), password)
    return None
