"""The activity log: who did what, when, and from where. Only administrators can read it.

On your own computer every entry goes straight into an SQLite file. Online that would use
up the saves of a month within days, because the file is kept in a Vercel Blob store. There
the copies of the server collect new entries in their shared memory, and save them together
about every half an hour. The page for administrators shows both.
"""

from __future__ import annotations

import logging
import os
import re
import secrets
import sqlite3
import threading
import time
from collections.abc import Callable
from dataclasses import astuple, dataclass
from pathlib import Path

from . import shared
from .database import BlobFile, LocalDatabase, OnlineDatabase, Unavailable

LOCAL_FILE = Path(__file__).resolve().parents[1] / "activity.db"

GROUPS = {
    "logins": ("login", "failed", "blocked", "logout", "idle"),
    "signups": ("signup_code", "signup", "reset_code", "reset"),
    "users": (
        "user_added", "made_admin", "made_user", "email_added", "password_set", "user_deleted",
        "renamed", "password_changed", "account_deleted", "closed", "opened", "cleared",
    ),
    "images": ("upload", "sample", "technique", "download"),
    # Work that was given up. Nobody waits for it, so otherwise it would fail unnoticed.
    "problems": ("email_failed", "job_failed"),
}  # fmt: skip
# How many of the newest entries are kept. Counted separately, so that wrong passwords
# or a busy lesson cannot push out what administrators have changed.
KEPT = {"failures": 1_000, "images": 3_000, "others": 4_000}
FAILURES = ("failed", "blocked")
DAYS = 90
LONGEST_TEXT = 200

TABLES = (
    """CREATE TABLE IF NOT EXISTS events (
        id TEXT PRIMARY KEY,
        kind TEXT NOT NULL,
        person TEXT NOT NULL,
        target TEXT NOT NULL,
        detail TEXT NOT NULL,
        address TEXT NOT NULL,
        browser TEXT NOT NULL
    ) WITHOUT ROWID""",
    "CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT NOT NULL)",
)
INSERT = "INSERT OR IGNORE INTO {} VALUES (?, ?, ?, ?, ?, ?, ?)"

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Event:
    # Starts with the time in milliseconds, so that sorting by it sorts by time.
    id: str
    kind: str
    person: str
    target: str
    detail: str
    address: str
    browser: str

    def describe(self) -> dict:
        details = {name: getattr(self, name) for name in self.__dataclass_fields__}
        return details | {"time": _time_of(self.id)}


def _time_of(event_id: str) -> int:
    return int(event_id.partition("-")[0])


def _now() -> int:
    return int(time.time() * 1000)


def clean(text: str) -> str:
    """One short line without invisible characters, which could hide or fake something."""
    visible = "".join(letter if letter.isprintable() else " " for letter in text)
    return " ".join(visible.split())[:LONGEST_TEXT]


BROWSERS = (
    (r"Edg(?:e|A|iOS)?/(\d+)", "Edge"),
    (r"(?:OPR|Opera)/(\d+)", "Opera"),
    (r"SamsungBrowser/(\d+)", "Samsung Internet"),
    (r"(?:Firefox|FxiOS)/(\d+)", "Firefox"),
    (r"(?:Chrome|CriOS)/(\d+)", "Chrome"),
    (r"Version/(\d+)\S* (?:Mobile\S* )?Safari", "Safari"),
)
SYSTEMS = (
    (r"iPhone", "iPhone"),
    (r"iPad", "iPad"),
    (r"Android", "Android"),
    (r"Windows", "Windows"),
    (r"Macintosh|Mac OS X", "Mac"),
    (r"CrOS", "ChromeOS"),
    (r"Linux", "Linux"),
)


def browser_name(agent: str) -> str:
    """Such as "Chrome 143, Windows". What is not known is shown as the browser sent it."""
    system = next((name for pattern, name in SYSTEMS if re.search(pattern, agent)), None)
    for pattern, name in BROWSERS:
        if found := re.search(pattern, agent):
            return f"{name} {found[1]}, {system}" if system else f"{name} {found[1]}"
    return clean(agent)[:80]


class Activity:
    def __init__(self, database: LocalDatabase | OnlineDatabase):
        self._database = database
        self._last = 0
        self._numbering = threading.Lock()

    def _new_id(self) -> str:
        """No two entries of this copy have the same time, so their order is kept."""
        with self._numbering:
            self._last = max(self._last + 1, _now())
            return f"{self._last:013}-{secrets.token_hex(4)}"

    def add(
        self,
        kind: str,
        person: str,
        target: str = "",
        detail: str = "",
        address: str = "",
        agent: str = "",
    ) -> None:
        self._remember(self._event(kind, person, target, detail, address, agent))

    def _event(
        self, kind: str, person: str, target: str, detail: str, address: str, agent: str
    ) -> Event:
        texts = (clean(text) for text in (person, target, detail, address))
        return Event(self._new_id(), kind, *texts, browser_name(agent))

    def clear(self, person: str, address: str = "", agent: str = "") -> None:
        """Delete all entries. A new one says who did it, so nobody can hide it."""
        event = self._event("cleared", person, "", "", address, agent)

        def work(connection: sqlite3.Connection) -> None:
            for table in TABLES:
                connection.execute(table)
            connection.execute("DELETE FROM events WHERE id < ?", [event.id])
            connection.execute(INSERT.format("events"), astuple(event))
            connection.execute("REPLACE INTO settings VALUES ('cleared', ?)", [event.id])

        self._database.change(work)
        self._forget_before(event.id)

    def _forget_before(self, cleared: str) -> None:
        """Called after the log was cleared, for entries that are not saved yet."""

    def _known_clear(self) -> str:
        """The entry about the last time the log was cleared, if others have told about it."""
        return ""

    def _remember(self, event: Event) -> None:
        self._save([event])

    def keep(self) -> None:
        """Called after every answer, when nobody is waiting anymore."""

    def close(self) -> None:
        """Called before the server stops."""

    def _unsaved(self) -> list[Event]:
        return []

    def _save(self, events: list[Event]) -> None:
        def work(connection: sqlite3.Connection) -> None:
            for table in TABLES:
                connection.execute(table)
            before = connection.total_changes
            # Another copy of the server can still have entries from before the log was cleared.
            cleared = _last_clear(connection)
            new = (astuple(event) for event in events if event.id >= cleared)
            connection.executemany(INSERT.format("events"), new)
            if connection.total_changes > before:
                self._count_save(connection)
                _remove_old(connection)

        self._database.change(work)

    def _count_save(self, connection: sqlite3.Connection) -> None:
        pass

    def page(self, number: int, size: int, group: str | None = None, search: str = "") -> dict:
        """One page of the log, newest first, and how many entries there are."""
        unsaved, cleared = self._unsaved(), self._known_clear()

        def work(connection: sqlite3.Connection) -> dict:
            return _select(connection, unsaved, cleared, number, size, group, search)

        def is_outdated(connection: sqlite3.Connection) -> bool:
            return _last_clear(connection) < cleared

        # Turning the pages within a few seconds does not need the newest file each time,
        # except when the log was cleared in the meantime.
        max_age = 0 if cleared and self._database.read(is_outdated, max_age=15) else 15
        found = self._database.read(work, max_age)
        if found is None:
            connection = sqlite3.connect(":memory:")
            connection.row_factory = sqlite3.Row
            found = work(connection)
            connection.close()
        return found


def _has_table(connection: sqlite3.Connection, name: str) -> bool:
    query = "SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?"
    return connection.execute(query, [name]).fetchone() is not None


def _last_clear(connection: sqlite3.Connection) -> str:
    """The entry about the last time the log was cleared. All others are newer."""
    if not _has_table(connection, "settings"):
        return ""
    row = connection.execute("SELECT value FROM settings WHERE name = 'cleared'").fetchone()
    return row["value"] if row else ""


def _remove_old(connection: sqlite3.Connection) -> None:
    oldest = _now() - DAYS * 24 * 60 * 60 * 1000
    connection.execute("DELETE FROM events WHERE id < ?", [f"{oldest:013}"])
    images = GROUPS["images"]
    for kinds, inside, most in (
        (FAILURES, "IN", KEPT["failures"]),
        (images, "IN", KEPT["images"]),
        (FAILURES + images, "NOT IN", KEPT["others"]),
    ):
        chosen = f"kind {inside} ({', '.join('?' * len(kinds))})"
        connection.execute(
            f"DELETE FROM events WHERE {chosen} AND id NOT IN"
            f" (SELECT id FROM events WHERE {chosen} ORDER BY id DESC LIMIT ?)",
            [*kinds, *kinds, most],
        )


def _select(
    connection: sqlite3.Connection,
    unsaved: list[Event],
    cleared: str,
    number: int,
    size: int,
    group: str | None,
    search: str,
) -> dict:
    # Temporary tables are not part of the file, so this changes nothing in it.
    connection.execute(TABLES[0].replace("TABLE", "TEMP TABLE").replace("events", "unsaved"))
    connection.executemany(INSERT.format("unsaved"), map(astuple, unsaved))
    source = "SELECT * FROM unsaved"
    if _has_table(connection, "events"):
        source += " UNION SELECT * FROM events"

    conditions, values = ["id >= ?"], [max(cleared, _last_clear(connection))]
    if group:
        conditions.append(f"kind IN ({', '.join('?' * len(GROUPS[group]))})")
        values += GROUPS[group]
    for word in clean(search).split():
        pattern = "%" + re.sub(r"([\\%_])", r"\\\1", word) + "%"
        columns = "person", "target", "detail", "address", "browser"
        conditions.append(f"({' OR '.join(f'{name} LIKE ? ESCAPE ?' for name in columns)})")
        values += [pattern, "\\"] * len(columns)

    chosen = f"FROM ({source}) WHERE {' AND '.join(conditions)}"
    total = connection.execute(f"SELECT COUNT(*) {chosen}", values).fetchone()[0]
    number = min(number, max(1, -(-total // size)))
    rows = connection.execute(
        f"SELECT * {chosen} ORDER BY id DESC LIMIT ? OFFSET ?",
        [*values, size, (number - 1) * size],
    )
    entries = [Event(*row).describe() for row in rows]
    return {"total": total, "page": number, "entries": entries}


class SharedActivity(Activity):
    """The log of the online version, where several copies of the server write."""

    # Each copy writes to one of these places. With several, they rarely meet.
    PLACES = 4
    MOST_IN_PLACE = 4_000
    KEEP_SHARED = 30 * 24 * 60 * 60

    # Image work happens often, so it is passed on together. Everything else goes at once.
    SHARE_AFTER = 20
    LOOK_AFTER = 10 * 60
    SAVE_AFTER = 30 * 60
    # When two copies write to one place at the same time, one of them loses. So every
    # entry is written again for a while, until it is found there.
    REPEAT = 60

    # The free plan allows 2,000 saves a month. See SAVES_AT_ONCE in accounts.py.
    SAVES_AT_ONCE = 100
    SAVES_A_DAY = 10

    def __init__(self, database: LocalDatabase | OnlineDatabase):
        super().__init__(database)
        self._own: dict[str, Event] = {}
        self._first_shared: dict[str, float] = {}
        self._place = int(shared.COPY, 16) % self.PLACES
        self._hurry = False
        self._shared_at = float("-inf")
        self._looked_at = float("-inf")
        self._oldest: int | None = None
        self._wait_until = 0.0
        self._lock = threading.Lock()
        self._saving = threading.Lock()

    def _remember(self, event: Event) -> None:
        with self._lock:
            self._own[event.id] = event
            self._hurry = self._hurry or event.kind not in GROUPS["images"]
            self._oldest = min(self._oldest or _now(), _time_of(event.id))

    @staticmethod
    def _address(place: int) -> str:
        return f"activity-{place}"

    def _read_place(self, place: int) -> dict[str, Event]:
        return {fields[0]: Event(*fields) for fields in shared.get(self._address(place)) or []}

    def _write_place(self, place: int, events: dict[str, Event]) -> None:
        newest = [astuple(events[key]) for key in sorted(events)[-self.MOST_IN_PLACE :]]
        shared.put(self._address(place), newest, self.KEEP_SHARED)

    def _share(self) -> None:
        with self._lock:
            own = dict(self._own)
            self._hurry = False
        self._shared_at = now = time.monotonic()
        if not own or not shared.is_there():
            return
        found = self._read_place(self._place)
        self._write_place(self._place, found | own)
        with self._lock:
            for key in own:
                first = self._first_shared.setdefault(key, now)
                if key in found and now - first > self.REPEAT:
                    self._first_shared.pop(key)
                    self._own.pop(key, None)

    def _unsaved(self) -> list[Event]:
        with self._lock:
            events = dict(self._own)
        for place in range(self.PLACES):
            events |= self._read_place(place)
        return list(events.values())

    def keep(self) -> None:
        now = time.monotonic()
        if self._own and (self._hurry or now - self._shared_at > self.SHARE_AFTER):
            self._share()
        if now - self._looked_at > self.LOOK_AFTER:
            # Entries of a copy that has stopped are saved by the next one.
            self._looked_at = now
            self._oldest = min((_time_of(event.id) for event in self._unsaved()), default=None)
        if self._oldest and _now() - self._oldest > self.SAVE_AFTER * 1000:
            self._save_all()

    def _save_all(self) -> None:
        if time.time() < self._wait_until or not self._saving.acquire(blocking=False):
            return
        try:
            events = self._unsaved()
            self._oldest = min((_time_of(event.id) for event in events), default=None)
            if not self._oldest or _now() - self._oldest < self.SAVE_AFTER * 1000:
                return  # Another copy was faster.
            self._save(events)
            saved = {event.id for event in events}
            self._drop(lambda key: key in saved)
        except Unavailable as error:
            log.warning("The activity log is saved later. %s", error)
            self._wait_until = time.time() + 10 * 60
        finally:
            self._saving.release()

    def _drop(self, is_done: Callable[[str], bool]) -> None:
        """Forget unsaved entries that are done with."""
        with self._lock:
            self._own = {k: v for k, v in self._own.items() if not is_done(k)}
            self._first_shared.clear()
        for place in range(self.PLACES):
            # Read again, because new entries can have arrived in the meantime.
            if found := self._read_place(place):
                self._write_place(place, {k: v for k, v in found.items() if not is_done(k)})
        self._oldest = None
        self._looked_at = float("-inf")

    def _forget_before(self, cleared: str) -> None:
        # First, because the other copies still have older entries, and a file with them.
        shared.put("activity-cleared", cleared, self.KEEP_SHARED)
        self._drop(lambda key: key < cleared)

    def _known_clear(self) -> str:
        return shared.get("activity-cleared") or ""

    def close(self) -> None:
        self._share()

    def _count_save(self, connection: sqlite3.Connection) -> None:
        now = time.time()
        row = connection.execute("SELECT value FROM settings WHERE name = 'saves'").fetchone()
        left, counted = map(float, (row["value"] if row else f"{self.SAVES_AT_ONCE} 0").split())
        left = min(self.SAVES_AT_ONCE, left + (now - counted) / 86_400 * self.SAVES_A_DAY)
        if left < 1:
            raise Unavailable("The saves of the log are used up for now.")
        connection.execute(
            "REPLACE INTO settings VALUES ('saves', ?)", [f"{left - 1:.4f} {now:.0f}"]
        )


def from_environment() -> Activity:
    if "VERCEL" in os.environ:
        preview = os.environ.get("VERCEL_ENV") == "preview"
        name = "activity-preview.db" if preview else "activity.db"
        return SharedActivity(OnlineDatabase(BlobFile(name)))
    return Activity(LocalDatabase(LOCAL_FILE))
