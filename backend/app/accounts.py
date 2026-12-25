"""Accounts: who can sign in, and who can manage the others.

The first account is called "admin". Its password comes from the environment
variable ``ADMIN_PASSWORD``. Students sign up on their own with their roll number and
the email address of the university. Administrators can add accounts on the page
"Users".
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
from dataclasses import dataclass
from pathlib import Path

from . import passwords, sessions
from .database import BlobFile, LocalDatabase, OnlineDatabase
from .limits import Limit
from .sessions import Ended, Session

FIRST_ADMIN = "admin"
LOCAL_FILE = Path(__file__).resolve().parents[1] / "accounts.db"

# Seconds that a copy of the accounts may be old. A removed account can therefore
# still be used for up to ten minutes on another copy of the server. The free plan
# allows 10,000 reads of the online file a month, and nobody can sign in after that.
USUAL_AGE = 10 * 60
RECENT_AGE = 2

USERNAME = re.compile(r"[^\W_][\w .@/+-]{1,39}")
# Such as Fa-23/BSCS/085. People also write fa23-bscs-85 or Fa-2023/BSCS/085.
ROLL_NUMBER = re.compile(
    r"(fa|sp|su)[ /_-]*(?:20)?(\d\d)[ /_-]*([a-z]{2,10}(?:-[a-z]{1,10})*)[ /_-]*(\d{1,4})", re.I
)
EMAIL_DOMAIN = "lgu.edu.pk"
# Without "+", because one person could sign up many times with name+1, name+2, and so on.
EMAIL = re.compile(
    rf"[a-z0-9][a-z0-9._%-]{{0,63}}@(?:[a-z0-9-]{{1,63}}\.)*{re.escape(EMAIL_DOMAIN)}"
)

# The free plan allows 2,000 saves of the online file a month. After that, nobody could
# sign in for 30 days. So signing up and new passwords by email can use 1,400 at most. The
# activity log can use another 400, and the rest is for what administrators do.
SAVES_AT_ONCE = 500
SAVES_A_DAY = 30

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
# Raised when the tables change. Older files are then brought up to date.
TABLES_VERSION = 1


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
    email: str | None = None

    def describe(self) -> dict:
        return {
            "id": self.id,
            "username": self.username,
            "email": self.email,
            "admin": self.admin,
            "created": self.created,
        }


# Compared with when a username is unknown, so that the answer takes equally long.
NOBODY = passwords.make_hash(secrets.token_hex())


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


def roll_number(text: str) -> str | None:
    """Written the usual way, or None when it is not a roll number."""
    found = ROLL_NUMBER.fullmatch(_tidy(text))
    if not found:
        return None
    term, year, program, number = found.groups()
    return f"{term.capitalize()}-{year}/{program.upper()}/{number.zfill(3)}"


def check_password(password: str, *names: str) -> str:
    if problem := passwords.problem_with(password, names):
        raise AccountError(problem)
    return password


def _new_hash(password: str, *names: str) -> str:
    return passwords.make_hash(check_password(password, *names))


def _user(row: sqlite3.Row | None) -> User | None:
    if row is None:
        return None
    return User(
        row["id"],
        row["username"],
        bool(row["admin"]),
        row["created"],
        row["password"],
        row["email"],
    )


def _by_id(connection: sqlite3.Connection, user_id: int) -> User | None:
    return _user(connection.execute("SELECT * FROM users WHERE id = ?", [user_id]).fetchone())


def _by_name(connection: sqlite3.Connection, username: str) -> User | None:
    query = "SELECT * FROM users WHERE lookup = ?"
    return _user(connection.execute(query, [_lookup(username)]).fetchone())


def _find(connection: sqlite3.Connection, name: str) -> User | None:
    """By username, by email address, or by a roll number that is written differently."""
    user = _by_name(connection, name)
    if user is None:
        query = "SELECT * FROM users WHERE email = ?"
        user = _user(connection.execute(query, [_lookup(name)]).fetchone())
    if user is None and (roll := roll_number(name)):
        for row in connection.execute("SELECT * FROM users"):
            if roll_number(row["username"]) == roll:
                return _user(row)
    return user


def _setting(connection: sqlite3.Connection, name: str) -> str | None:
    row = connection.execute("SELECT value FROM settings WHERE name = ?", [name]).fetchone()
    return row and row["value"]


def _set(connection: sqlite3.Connection, name: str, value: str) -> None:
    connection.execute("REPLACE INTO settings VALUES (?, ?)", [name, value])


def _count_save(connection: sqlite3.Connection) -> None:
    """Refuses when students have used up their part of the saves."""
    now = time.time()
    left, counted = map(float, (_setting(connection, "saves") or f"{SAVES_AT_ONCE} 0").split())
    left = min(SAVES_AT_ONCE, left + (now - counted) / (24 * 60 * 60) * SAVES_A_DAY)
    if left < 1:
        raise AccountError("Too many changes this month. Try again tomorrow.", 429)
    _set(connection, "saves", f"{left - 1:.4f} {now:.0f}")


def _insert(
    connection: sqlite3.Connection,
    username: str,
    password: str,
    admin: bool,
    email: str | None = None,
) -> User:
    created = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    cursor = connection.execute(
        "INSERT INTO users (username, lookup, password, admin, created, email)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        [username, _lookup(username), password, admin, created, email],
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
        self._ended = Ended()
        # Separate, so that failed sign-ins do not disturb those who are signed in.
        self._for_sign_in = Allowance()
        self._for_tokens = Allowance()

    def _read(self, work, max_age: float, allowance: Allowance | None = None):
        if allowance and self._database.is_older(max_age) and not allowance.take():
            max_age = USUAL_AGE

        def when_ready(connection: sqlite3.Connection):
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            return (work(connection),) if version >= TABLES_VERSION else None

        result = self._database.read(when_ready, max_age)
        if result is None:
            self._database.change(self._set_up)
            result = self._database.read(when_ready, USUAL_AGE)
        return result[0]

    def _set_up(self, connection: sqlite3.Connection) -> None:
        """Make the tables and the first account, unless they are there already."""
        for table in TABLES:
            connection.execute(table)
        columns = [row["name"] for row in connection.execute("PRAGMA table_info(users)")]
        if "email" not in columns:
            connection.execute("ALTER TABLE users ADD COLUMN email TEXT")
        connection.execute("CREATE UNIQUE INDEX IF NOT EXISTS users_email ON users (email)")
        connection.execute(f"PRAGMA user_version = {TABLES_VERSION}")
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
        password = passwords.make_hash(self._admin_password)
        _set(connection, "first_password", password)
        connection.execute("DELETE FROM users WHERE lookup = ?", [FIRST_ADMIN])
        return _insert(connection, FIRST_ADMIN, password, True)

    def _first_password_was_used(self, connection: sqlite3.Connection) -> bool:
        used = _setting(connection, "first_password")
        return used is not None and passwords.matches(self._admin_password, used)

    # Signing in

    def prepare(self) -> None:
        """Have the accounts at hand before somebody signs in, so that it is fast."""
        self._read(lambda connection: True, USUAL_AGE)

    def sign_in(self, username: str, password: str) -> User | None:
        if len(password) > passwords.LONGEST:
            return None
        tried = None
        for max_age, allowance in (USUAL_AGE, None), (RECENT_AGE, self._for_sign_in):
            user = self._read(
                lambda connection: _find(connection, username), max_age, allowance
            )
            stored = user.password if user else NOBODY
            if stored == tried:
                break
            if passwords.matches(password, stored) and user:
                return user
            tried = stored
        is_first = _lookup(username) == FIRST_ADMIN and self._admin_password
        typed, first = (text.encode(errors="replace") for text in (password, self._admin_password))
        if is_first and hmac.compare_digest(typed, first):
            if not self._read(self._first_password_was_used, USUAL_AGE):
                return self._database.change(self._reset_first_admin)
        return None

    def key(self) -> str:
        """For signatures. It never leaves the server."""
        return self._read(lambda connection: _setting(connection, "key"), USUAL_AGE)

    def new_token(self, user: User, session: Session | None = None) -> str:
        """What the browser keeps in its cookie, for a new session or to go on with one.

        Signed, so that it cannot be made up, and tied to the current password.
        """
        now = int(time.time())
        session_id, started = (
            (session.id, session.started) if session else (secrets.token_hex(12), now)
        )
        content = f"{user.id}.{session_id}.{started}.{now}.{fingerprint(user)}"
        return f"{content}.{_sign(self.key(), content)}"

    def user_of(self, token: str | None) -> User | None:
        session = self.session_of(token)
        return session and session.user

    def session_of(self, token: str | None) -> Session | None:
        """The session, unless it is over."""
        content, _, signature = (token or "").rpartition(".")
        if not content:
            return None
        signed = _sign(self.key(), content).encode()
        if not hmac.compare_digest(signature.encode(errors="replace"), signed):
            return None
        parts = content.split(".")
        if len(parts) != 5:
            return None  # From an older version, where sessions had no number.
        user_id, session_id, started, used, state = parts
        if sessions.is_over(int(started), int(used)) or session_id in self._ended:
            return None
        user = self._still_valid(int(user_id), state, int(used))
        return user and Session(session_id, user, int(started), int(used))

    def end(self, session: Session) -> None:
        """Log out. A copy of the cookie does not work anymore either."""
        self._ended.add(session)

    def _still_valid(self, user_id: int, state: str, made: int) -> User | None:
        """The user, unless the password was changed after the token was made."""
        # A token that is newer than this copy of the accounts can belong to a change
        # that is not in the copy yet. One second is added because tokens have no fractions.
        since_then = max(0, time.time() - made - 1)
        recent = min(RECENT_AGE, since_then)
        # Such a token leads to one read only, so a whole class can sign up at once.
        is_new = self._database.is_older(since_then)
        for max_age, allowance in (
            (USUAL_AGE, None),
            (recent, None if is_new else self._for_tokens),
        ):
            user = self._read(
                lambda connection: _by_id(connection, user_id), max_age, allowance
            )
            if user and fingerprint(user) == state:
                return user
        return None

    # Signing up, and choosing a new password by email

    @staticmethod
    def check_new(username: str, email: str) -> tuple[str, str]:
        """The roll number and the email address, written the usual way."""
        roll = roll_number(username)
        if not roll:
            raise AccountError("Enter your roll number like this: Fa-23/BSCS/085.")
        email = _lookup(email)
        if not EMAIL.fullmatch(email):
            raise AccountError(f"Use your university email address, which ends in {EMAIL_DOMAIN}.")
        return roll, email

    def owner_of(self, roll: str, email: str) -> User | None:
        """Who already has an account with this email address or roll number."""

        def work(connection: sqlite3.Connection) -> User | None:
            return _find(connection, email) or _find(connection, roll)

        return self._read(work, USUAL_AGE)

    def join(self, username: str, email: str, password: str) -> User:
        """Add somebody whose email address was confirmed."""
        hashed = _new_hash(password, username, email)

        def work(connection: sqlite3.Connection) -> User:
            if _find(connection, email) or _find(connection, username):
                text = "Somebody has signed up with this roll number or email address already."
                raise AccountError(text, 409)
            _count_save(connection)
            return _insert(connection, username, hashed, False, email)

        return self._database.change(work)

    @staticmethod
    def usual_name(name: str) -> str:
        """A roll number the way it is usually written, or else the name in lower case."""
        return roll_number(name) or _lookup(name)

    def known_as(self, name: str) -> str:
        """What the activity log says for a name that somebody typed in.

        It is empty when nobody has this name and it does not look like one, because people
        sometimes type their password into the wrong field.
        """
        user = self._read(lambda connection: _find(connection, name), USUAL_AGE)
        if user:
            return user.username
        usual = self.usual_name(name)
        return usual if roll_number(usual) or EMAIL.fullmatch(usual) else ""

    def find(self, name: str) -> User | None:
        """By username, roll number, or email address."""
        for max_age, allowance in (USUAL_AGE, None), (RECENT_AGE, self._for_sign_in):
            user = self._read(lambda connection: _find(connection, name), max_age, allowance)
            if user and user.email:
                return user
        return user

    def renew(self, name: str, password: str) -> User | None:
        """A new password for somebody who has shown a code from the email."""
        user = self.find(name)
        if user is None or user.email is None:
            return None
        hashed = _new_hash(password, user.username, user.email)

        def work(connection: sqlite3.Connection) -> User | None:
            _count_save(connection)
            connection.execute("UPDATE users SET password = ? WHERE id = ?", [hashed, user.id])
            return _by_id(connection, user.id)

        return self._database.change(work)

    # Managing users

    def all(self, actor: User) -> list[User]:
        def work(connection: sqlite3.Connection) -> list[User]:
            _require_admin(connection, actor)
            rows = connection.execute("SELECT * FROM users ORDER BY admin DESC, lookup")
            return [_user(row) for row in rows]

        return self._read(work, 0)

    def add(self, actor: User, username: str, password: str, admin: bool) -> User:
        username = _check_username(username)
        hashed = _new_hash(password, username)

        def work(connection: sqlite3.Connection) -> User:
            _require_admin(connection, actor)
            if _by_name(connection, username):
                raise AccountError(f"There is already a user named {username}.", 409)
            return _insert(connection, username, hashed, admin)

        return self._database.change(work)

    def update(
        self, actor: User, user_id: int, password: str | None = None, admin: bool | None = None
    ) -> User:
        hashed = None if password is None else _new_hash(password)

        def work(connection: sqlite3.Connection) -> User:
            _require_admin(connection, actor)
            user = _by_id(connection, user_id)
            if user is None:
                raise AccountError("This user no longer exists.", 404)
            if password is not None:
                check_password(password, user.username, user.email or "")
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

    def remove(self, actor: User, user_id: int) -> User | None:
        """The user that was deleted, or None when somebody else was faster."""

        def work(connection: sqlite3.Connection) -> User | None:
            _require_admin(connection, actor)
            # So there is always at least one administrator left.
            if user_id == actor.id:
                raise AccountError("You cannot delete your own account.")
            user = _by_id(connection, user_id)
            connection.execute("DELETE FROM users WHERE id = ?", [user_id])
            return user

        return self._database.change(work)


def _sign(key: str, content: str) -> str:
    return hmac.new(bytes.fromhex(key), content.encode(), hashlib.sha256).hexdigest()


def fingerprint(user: User) -> str:
    """Changes with the password, which ends the sessions that used the old one."""
    return hashlib.sha256(user.password.encode()).hexdigest()[:16]


class Attempts:
    """Slows down guessing. Counts the failed sign-ins of the last few minutes."""

    WINDOW = 5 * 60
    PER_USER = 8
    PER_ADDRESS = 80  # A whole class can share one address.

    def __init__(self) -> None:
        self._by_user = Limit("login-user", self.PER_USER, self.WINDOW)
        self._by_address = Limit("login-address", self.PER_ADDRESS, self.WINDOW)

    def take(self, address: str, username: str) -> bool:
        """Count a sign-in as failed, before the password is checked.

        Otherwise many passwords could be tried at the same time, before one was counted.
        """
        user = address, _lookup(username)
        # Others at this address must not suffer when somebody goes on after the limit.
        if self._by_user.reached(user) or not self._by_address.take(address):
            return False
        return self._by_user.take(user)

    def passed(self, address: str, username: str) -> None:
        """The password was right after all."""
        self._by_user.give_back((address, _lookup(username)))
        self._by_address.give_back(address)


def from_environment() -> Accounts | None:
    """The accounts, or None when this computer is used without any."""
    password = os.environ.get("ADMIN_PASSWORD", "")
    if "VERCEL" in os.environ:
        # Previews of a new version must not change the accounts of the real site.
        preview = os.environ.get("VERCEL_ENV") == "preview"
        name = "accounts-preview.db" if preview else "accounts.db"
        return Accounts(OnlineDatabase(BlobFile(name)), password)
    if password or LOCAL_FILE.exists():
        return Accounts(LocalDatabase(LOCAL_FILE), password)
    return None
