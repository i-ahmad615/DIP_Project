"""Where the SQLite files with the accounts and the activity log are kept.

On your own computer it is an ordinary file. Online, the disk of the server is
emptied whenever the server sleeps, so there the files live in a private Vercel
Blob store. The server works with a copy, and sends it back after every change.
"""

from __future__ import annotations

import json
import logging
import os
import random
import sqlite3
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import TypeVar

T = TypeVar("T")
Work = Callable[[sqlite3.Connection], T]

log = logging.getLogger(__name__)


class Unavailable(Exception):
    """The file cannot be read or changed right now."""


@contextmanager
def _open(path: Path) -> Iterator[sqlite3.Connection]:
    """One transaction, which is undone when an error happens inside it."""
    connection = sqlite3.connect(path, timeout=10, isolation_level=None)
    connection.row_factory = sqlite3.Row
    # What is deleted must not stay in the unused parts of the file.
    connection.execute("PRAGMA secure_delete = ON")
    try:
        connection.execute("BEGIN IMMEDIATE")
        yield connection
        connection.execute("COMMIT")
    finally:
        connection.close()


class LocalDatabase:
    """The SQLite file on this computer."""

    def __init__(self, path: Path):
        self._path = path

    def is_older(self, max_age: float) -> bool:
        """Whether reading with this ``max_age`` would need the online file."""
        return False

    def read(self, work: Work[T], max_age: float) -> T | None:
        """The result of ``work``, or None when there is no file yet."""
        if not self._path.exists() or self._path.stat().st_size == 0:
            return None
        with _open(self._path) as connection:
            return work(connection)

    def change(self, work: Work[T]) -> T:
        # Only the owner of the file may read it, because it holds the password hashes.
        self._path.touch(mode=0o600)
        with _open(self._path) as connection:
            return work(connection)


# Vercel sends a short-lived token along with every request.
request_token: ContextVar[str | None] = ContextVar("request_token", default=None)


class BlobFile:
    """One file in a private Vercel Blob store."""

    API = "https://vercel.com/api/blob"

    def __init__(self, name: str):
        self._name = name

    def _access(self) -> tuple[str, str, dict[str, str]]:
        """The address of the file, the token, and what identifies the store."""
        token = os.environ.get("BLOB_READ_WRITE_TOKEN", "")
        store = os.environ.get("BLOB_STORE_ID", "").removeprefix("store_")
        extra = {}
        if token:
            store = token.removeprefix("vercel_blob_rw_").partition("_")[0]
        elif store and request_token.get():
            token = request_token.get()
            extra = {"x-vercel-blob-store-id": store}
        else:
            raise Unavailable("No Blob store is connected to this project.")
        address = f"https://{store.lower()}.private.blob.vercel-storage.com/{self._name}"
        return address, token, extra

    def _send(self, request: urllib.request.Request, token: str):
        request.add_header("Authorization", f"Bearer {token}")
        return urllib.request.urlopen(request, timeout=10)

    def download(self) -> tuple[bytes, str] | None:
        """The newest content and its version, or None when there is no file."""
        address, token, _ = self._access()
        try:
            # Without cache=0, content of up to a minute ago can come back.
            with self._send(urllib.request.Request(f"{address}?cache=0"), token) as response:
                return response.read(), response.headers["ETag"].removeprefix("W/")
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return None
            raise Unavailable(f"Reading {self._name} failed: {error}") from error
        except OSError as error:
            raise Unavailable(f"Reading {self._name} failed: {error}") from error

    def upload(self, data: bytes, version: str | None) -> str | None:
        """Replace that version, or None when somebody else was faster."""
        _, token, extra = self._access()
        headers = {
            **extra,
            "x-api-version": "12",
            "x-vercel-blob-access": "private",
            "x-content-type": "application/vnd.sqlite3",
            "x-add-random-suffix": "0",
            "x-allow-overwrite": "1" if version else "0",
            "x-cache-control-max-age": "60",
        }
        if version:
            headers["x-if-match"] = version
        address = f"{self.API}?{urllib.parse.urlencode({'pathname': self._name})}"
        request = urllib.request.Request(address, data, headers, method="PUT")
        try:
            with self._send(request, token) as response:
                return json.load(response)["etag"]
        except urllib.error.HTTPError as error:
            reason = error.read(2000).decode(errors="replace")
            if error.code == 412 or (version is None and "already exists" in reason):
                return None
            raise Unavailable(f"Saving {self._name} failed: {error} {reason}") from error
        except OSError as error:
            raise Unavailable(f"Saving {self._name} failed: {error}") from error


PAUSE_AFTER_FAILURE = 30  # seconds


class OnlineDatabase:
    """The SQLite file in the Blob store, with a copy on the disk of this server."""

    def __init__(self, file: BlobFile):
        self._file = file
        self._folder = Path(tempfile.mkdtemp(prefix="database-"))
        self._copy: Path | None = None
        self._version: str | None = None
        self._checked = float("-inf")
        self._failed = float("-inf")
        self._lock = threading.Lock()

    def _keep(self, path: Path | None, version: str | None) -> None:
        old, self._copy, self._version = self._copy, path, version
        self._checked = time.monotonic()
        if old:
            old.unlink(missing_ok=True)

    def _new_file(self, data: bytes) -> Path:
        handle, name = tempfile.mkstemp(suffix=".db", dir=self._folder)
        with os.fdopen(handle, "wb") as file:
            file.write(data)
        return Path(name)

    def _refresh(self) -> None:
        found = self._file.download()
        if found is None:
            self._keep(None, None)
        elif found[1] != self._version or self._copy is None:
            self._keep(self._new_file(found[0]), found[1])
        else:
            self._checked = time.monotonic()

    def is_older(self, max_age: float) -> bool:
        return time.monotonic() - self._checked > max_age

    def read(self, work: Work[T], max_age: float) -> T | None:
        """The result of ``work`` on a copy that is at most ``max_age`` seconds old."""
        with self._lock:
            # When the store does not answer, waiting for it each time would be slow.
            pause = max_age > 0 and time.monotonic() - self._failed < PAUSE_AFTER_FAILURE
            if self._copy is None or (self.is_older(max_age) and not pause):
                try:
                    self._refresh()
                except Unavailable as error:
                    if self._copy is None:
                        raise
                    self._failed = time.monotonic()
                    log.warning("Working with an older copy. %s", error)
            if self._copy is None:
                return None
            with _open(self._copy) as connection:
                return work(connection)

    def change(self, work: Work[T]) -> T:
        with self._lock:
            for attempt in range(8):
                # Several copies of the server that repeat at once would meet again.
                time.sleep(random.uniform(0, 0.1 * attempt))
                self._refresh()
                before = self._copy.read_bytes() if self._copy else b""
                path = self._new_file(before)
                try:
                    with _open(path) as connection:
                        result = work(connection)
                    after = path.read_bytes()
                    if after == before:
                        version = self._version
                    else:
                        version = self._file.upload(after, self._version)
                except BaseException:
                    path.unlink(missing_ok=True)
                    raise
                if version:
                    self._keep(path, version)
                    return result
                path.unlink(missing_ok=True)
        raise Unavailable("The file was changed by others at the same time.")
