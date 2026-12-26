"""Accounts: who can sign in, and who can manage the others.

People sign in with their email address. Their name is only shown, so several people can
have the same one. Everybody can sign up on their own, and administrators can add accounts
on the page "Users".

The first account has no email address. Somebody signs in to it as "admin", with the
password from the environment variable ``ADMIN_PASSWORD``.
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
from .maintenance import Maintenance
from .sessions import Ended, Session

FIRST_ADMIN = "admin"
LOCAL_FILE = Path(__file__).resolve().parents[1] / "accounts.db"

# Seconds that a copy of the accounts may be old. A removed account can therefore
# still be used for up to ten minutes on another copy of the server. The free plan
# allows 10,000 reads of the online file a month, and nobody can sign in after that.
USUAL_AGE = 10 * 60
RECENT_AGE = 2

SHORTEST_NAME, LONGEST_NAME = 2, 60
# Of every provider. Only one address, and nothing that means something else in an email.
# Without "+", because name+1, name+2, and so on belong to the same person, who could then
# sign up many times. Strangers could also fill the mailbox of somebody with codes.
EMAIL = re.compile(
    r"(?=.{1,200}\Z)(?=[^@]{1,64}@)"
    r"[a-z0-9_][a-z0-9_%'-]*(?:\.[a-z0-9_%'-]+)*"
    r"@(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:[a-z]{2,63}|xn--[a-z0-9-]{1,59})"
)

# The free plan allows 2,000 saves of the online file a month. After that, nobody could
# sign in for 30 days. So signing up and new passwords by email can use 1,400 at most. The
# activity log can use another 400, and the rest is for what administrators do.
SAVES_AT_ONCE = 500
SAVES_A_DAY = 30

TABLES = (
    """CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT UNIQUE,
        password TEXT NOT NULL,
        admin INTEGER NOT NULL,
        created TEXT NOT NULL
    )""",
    "CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT NOT NULL)",
)
# Raised when the tables change. Older files are then brought up to date.
TABLES_VERSION = 2

TAKEN = "There is an account with this email address already."


class AccountError(Exception):
    """A request about accounts that cannot be done. The message is for the user."""

    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def label(name: str, email: str | None) -> str:
    """How the activity log writes somebody. The name alone would not say who it was."""
    return f"{name} <{email}>" if email else name


@dataclass(frozen=True)
class User:
    id: int
    name: str
    # Only accounts from before everybody needed one, and the first one, have none.
    email: str | None
    admin: bool
    created: str
    password: str

    @property
    def label(self) -> str:
        return label(self.name, self.email)

    def describe(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "email": self.email,
            "admin": self.admin,
            "created": self.created,
        }


# Compared with when an email address is unknown, so that the answer takes equally long.
NOBODY = passwords.make_hash(secrets.token_hex())


def _tidy(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).split())


def usual_email(email: str) -> str:
    """Upper and lower case make no difference when signing in."""
    return _tidy(email).casefold()


def check_email(email: str) -> str:
    email = usual_email(email)
    if EMAIL.fullmatch(email):
        return email
    if EMAIL.fullmatch(re.sub(r"\+[^@]*", "", email)):
        raise AccountError("Leave out the “+” in your email address, and what follows it.")
    raise AccountError("Enter a complete email address, such as name@example.com.")


def check_name(name: str) -> str:
    """The name, written with single spaces. Letters of all languages are fine."""
    name = _tidy(name)
    # Marks belong to letters, such as the vowel signs of Urdu.
    fine = all(letter in " .'’-" or unicodedata.category(letter)[0] in "LMN" for letter in name)
    if not (SHORTEST_NAME <= len(name) <= LONGEST_NAME and fine and name[0].isalpha()):
        raise AccountError(
            f"A name has {SHORTEST_NAME} to {LONGEST_NAME} characters: letters, digits, spaces, "
            "and . ' -. It starts with a letter."
        )
    return name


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
        row["name"],
        row["email"],
        bool(row["admin"]),
        row["created"],
        row["password"],
    )


def _by_id(connection: sqlite3.Connection, user_id: int) -> User | None:
    return _user(connection.execute("SELECT * FROM users WHERE id = ?", [user_id]).fetchone())


def _first_admin(connection: sqlite3.Connection) -> User | None:
    user_id = _setting(connection, "first_admin")
    return _by_id(connection, int(user_id)) if user_id else None


def _find(connection: sqlite3.Connection, email: str) -> User | None:
    """Who signs in with this email address. "admin" is good for the first account, but
    only until that has an address."""
    email = usual_email(email)
    if email == FIRST_ADMIN:
        first = _first_admin(connection)
        return first if first and not first.email else None
    return _user(connection.execute("SELECT * FROM users WHERE email = ?", [email]).fetchone())


def _setting(connection: sqlite3.Connection, name: str) -> str | None:
    row = connection.execute("SELECT value FROM settings WHERE name = ?", [name]).fetchone()
    return row and row["value"]


def _set(connection: sqlite3.Connection, name: str, value: str) -> None:
    connection.execute("REPLACE INTO settings VALUES (?, ?)", [name, value])


def _count_save(connection: sqlite3.Connection) -> None:
    """Refuses when people without an administrator have used up their part of the saves."""
    now = time.time()
    left, counted = map(float, (_setting(connection, "saves") or f"{SAVES_AT_ONCE} 0").split())
    left = min(SAVES_AT_ONCE, left + (now - counted) / (24 * 60 * 60) * SAVES_A_DAY)
    if left < 1:
        raise AccountError("Too many changes this month. Try again tomorrow.", 429)
    _set(connection, "saves", f"{left - 1:.4f} {now:.0f}")


def _insert(
    connection: sqlite3.Connection, name: str, email: str | None, password: str, admin: bool
) -> User:
    created = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    cursor = connection.execute(
        "INSERT INTO users (name, email, password, admin, created) VALUES (?, ?, ?, ?, ?)",
        [name, email, password, admin, created],
    )
    return _by_id(connection, cursor.lastrowid)


def _remove_usernames(connection: sqlite3.Connection, columns: list[str]) -> None:
    """In the first version everybody had a username of their own. It becomes the name."""
    query = "SELECT id FROM users WHERE lookup = ?"
    first = connection.execute(query, [FIRST_ADMIN]).fetchone()
    connection.execute("DROP INDEX IF EXISTS users_email")
    connection.execute("ALTER TABLE users RENAME TO old_users")
    connection.execute(TABLES[0])
    email = "email" if "email" in columns else "NULL"
    connection.execute(
        "INSERT INTO users (id, name, email, password, admin, created)"
        f" SELECT id, username, {email}, password, admin, created FROM old_users"
    )
    # So that the number of a deleted account is still never given to somebody else.
    connection.execute(
        "UPDATE sqlite_sequence SET seq = (SELECT seq FROM sqlite_sequence"
        " WHERE name = 'old_users') WHERE name = 'users'"
    )
    connection.execute("DROP TABLE old_users")
    if first:
        _set(connection, "first_admin", str(first["id"]))


def _require_unchanged(connection: sqlite3.Connection, user: User) -> None:
    """Looks again, because the password was compared with a copy that can be older."""
    current = _by_id(connection, user.id)
    if current is None or current.password != user.password:
        raise AccountError("Your account was changed a moment ago. Log in again.", 409)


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
        self.maintenance = Maintenance(self._is_closed)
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
        columns = [row["name"] for row in connection.execute("PRAGMA table_info(users)")]
        if "username" in columns:
            _remove_usernames(connection, columns)
        for table in TABLES:
            connection.execute(table)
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
        first = _first_admin(connection)
        if first is None:
            first = _insert(connection, FIRST_ADMIN, None, password, True)
            _set(connection, "first_admin", str(first.id))
        query = "UPDATE users SET password = ?, admin = 1 WHERE id = ?"
        connection.execute(query, [password, first.id])
        return _by_id(connection, first.id)

    def _first_password_was_used(self, connection: sqlite3.Connection) -> bool:
        used = _setting(connection, "first_password")
        return used is not None and passwords.matches(self._admin_password, used)

    # Signing in

    def prepare(self) -> None:
        """Have the accounts at hand before somebody signs in, so that it is fast."""
        self._read(lambda connection: True, USUAL_AGE)

    def sign_in(self, email: str, password: str) -> User | None:
        if len(password) > passwords.LONGEST:
            return None
        tried = None
        for max_age, allowance in (USUAL_AGE, None), (RECENT_AGE, self._for_sign_in):
            user = self._read(lambda connection: _find(connection, email), max_age, allowance)
            stored = user.password if user else NOBODY
            if stored == tried:
                break
            if passwords.matches(password, stored) and user:
                return user
            tried = stored
        is_first = usual_email(email) == FIRST_ADMIN and self._admin_password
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
        content = f"{user.id}.{session_id}.{started}.{now}.{state_of(user)}"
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
        found = None
        for max_age, allowance in (
            (USUAL_AGE, None),
            (recent, None if is_new else self._for_tokens),
        ):
            user = self._read(
                lambda connection: _by_id(connection, user_id), max_age, allowance
            )
            if user is None or not state.startswith(fingerprint(user.password)):
                continue
            found = user
            # Somebody who changed their name must not see the old one again.
            if not is_new or state == state_of(user):
                break
        return found

    # Under maintenance

    def _is_closed(self) -> bool:
        return self._read(lambda connection: _setting(connection, "closed") == "yes", USUAL_AGE)

    def close_site(self, actor: User, closed: bool) -> bool:
        """Let only administrators in, or everybody again. Returns whether that is new."""
        value = "yes" if closed else "no"

        def work(connection: sqlite3.Connection) -> bool:
            _require_admin(connection, actor)
            if (_setting(connection, "closed") or "no") == value:
                return False
            _set(connection, "closed", value)
            return True

        changed = self._database.change(work)
        self.maintenance.tell(closed)
        return changed

    # Signing up, and choosing a new password by email

    def owner_of(self, email: str) -> User | None:
        """Who already has an account with this email address."""
        return self._read(lambda connection: _find(connection, email), USUAL_AGE)

    def join(self, name: str, email: str, password: str) -> User:
        """Add somebody whose email address was confirmed."""
        hashed = _new_hash(password, name, email)

        def work(connection: sqlite3.Connection) -> User:
            if _find(connection, email):
                raise AccountError(TAKEN, 409)
            _count_save(connection)
            return _insert(connection, name, email, hashed, False)

        return self._database.change(work)

    def known_as(self, typed: str) -> str:
        """What the activity log says for an email address that somebody typed in.

        It is empty when it is not an address, because people sometimes type their password
        into the wrong field.
        """
        if user := self.owner_of(typed):
            return user.label
        typed = usual_email(typed)
        return typed if typed == FIRST_ADMIN or EMAIL.fullmatch(typed) else ""

    def find(self, email: str) -> User | None:
        for max_age, allowance in (USUAL_AGE, None), (RECENT_AGE, self._for_sign_in):
            user = self._read(lambda connection: _find(connection, email), max_age, allowance)
            if user:
                return user
        return None

    def renew(self, email: str, password: str) -> User | None:
        """A new password for somebody who has shown a code from the email."""
        user = self.find(email)
        if user is None:
            return None
        hashed = _new_hash(password, user.name, email)

        def work(connection: sqlite3.Connection) -> User | None:
            _count_save(connection)
            connection.execute("UPDATE users SET password = ? WHERE id = ?", [hashed, user.id])
            return _by_id(connection, user.id)

        return self._database.change(work)

    # What people do with their own account

    def change_own(self, user: User, name: str | None = None, password: str | None = None) -> User:
        name = user.name if name is None else check_name(name)
        hashed = user.password if password is None else _new_hash(password, name, user.email or "")

        def work(connection: sqlite3.Connection) -> User:
            _require_unchanged(connection, user)
            _count_save(connection)
            query = "UPDATE users SET name = ?, password = ? WHERE id = ?"
            connection.execute(query, [name, hashed, user.id])
            return _by_id(connection, user.id)

        return self._database.change(work)

    def close(self, user: User) -> None:
        """Delete the own account."""

        def work(connection: sqlite3.Connection) -> None:
            _require_unchanged(connection, user)
            query = "SELECT COUNT(*) FROM users WHERE admin = 1 AND id != ?"
            if user.admin and not connection.execute(query, [user.id]).fetchone()[0]:
                raise AccountError(
                    "You are the only administrator. Make somebody else an administrator first."
                )
            _count_save(connection)
            connection.execute("DELETE FROM users WHERE id = ?", [user.id])

        self._database.change(work)

    # Managing users

    def all(self, actor: User) -> list[User]:
        def work(connection: sqlite3.Connection) -> list[User]:
            _require_admin(connection, actor)
            rows = connection.execute("SELECT * FROM users ORDER BY admin DESC, name COLLATE NOCASE, id")
            return [_user(row) for row in rows]

        return self._read(work, 0)

    def add(self, actor: User, name: str, email: str, password: str, admin: bool) -> User:
        name, email = check_name(name), check_email(email)
        hashed = _new_hash(password, name, email)

        def work(connection: sqlite3.Connection) -> User:
            _require_admin(connection, actor)
            if _find(connection, email):
                raise AccountError(TAKEN, 409)
            return _insert(connection, name, email, hashed, admin)

        return self._database.change(work)

    def update(
        self,
        actor: User,
        user_id: int,
        password: str | None = None,
        admin: bool | None = None,
        email: str | None = None,
    ) -> User:
        hashed = None if password is None else _new_hash(password)
        email = None if email is None else check_email(email)

        def work(connection: sqlite3.Connection) -> User:
            _require_admin(connection, actor)
            user = _by_id(connection, user_id)
            if user is None:
                raise AccountError("This user no longer exists.", 404)
            if password is not None:
                check_password(password, user.name, user.email or "")
            if admin is not None and admin != user.admin:
                if user_id == actor.id:
                    raise AccountError("Another administrator has to change your role.")
                connection.execute("UPDATE users SET admin = ? WHERE id = ?", [admin, user_id])
            if email is not None:
                if user.email:
                    raise AccountError("This user has an email address already.", 409)
                if _find(connection, email):
                    raise AccountError(TAKEN, 409)
                connection.execute("UPDATE users SET email = ? WHERE id = ?", [email, user_id])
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
                raise AccountError("Delete your own account on the page “My profile”.")
            user = _by_id(connection, user_id)
            connection.execute("DELETE FROM users WHERE id = ?", [user_id])
            return user

        return self._database.change(work)


def _sign(key: str, content: str) -> str:
    return hmac.new(bytes.fromhex(key), content.encode(), hashlib.sha256).hexdigest()


def fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def state_of(user: User) -> str:
    """The first half changes with the password, which ends the sessions that used the old
    one. The second half changes with the name, and tells when a copy is out of date."""
    return fingerprint(user.password) + fingerprint(user.name)


class Attempts:
    """Slows down guessing. Counts the failed sign-ins of the last few minutes."""

    WINDOW = 5 * 60
    PER_USER = 8
    PER_ADDRESS = 80  # A whole class can share one address.

    def __init__(self) -> None:
        self._by_user = Limit("login-user", self.PER_USER, self.WINDOW)
        self._by_address = Limit("login-address", self.PER_ADDRESS, self.WINDOW)

    def take(self, address: str, email: str) -> bool:
        """Count a sign-in as failed, before the password is checked.

        Otherwise many passwords could be tried at the same time, before one was counted.
        """
        user = address, usual_email(email)
        # Others at this address must not suffer when somebody goes on after the limit.
        if self._by_user.reached(user) or not self._by_address.take(address):
            return False
        return self._by_user.take(user)

    def passed(self, address: str, email: str) -> None:
        """The password was right after all."""
        self._by_user.give_back((address, usual_email(email)))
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
