"""Limits for guessing and computing, also when several copies of the server run."""

import io
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import unquote

import numpy as np
import pytest

from app import imaging, limits, main, shared, work
from app.accounts import Attempts
from app.limits import Limit
from app.sessions import Ended, Session
from app.work import MEGABYTE, Room, TooMuch, Workshop

from .conftest import png
from .test_accounts import accounts, clock, fresh, server, sign_in  # noqa: F401


class FakeCache:
    """Answers like the Runtime Cache of Vercel, as far as this application uses it."""

    HEADERS = {
        "x-vercel-sc-host": "cache.vercel-infra.com",
        "x-vercel-sc-basepath": "/base",
        "x-vercel-sc-headers": json.dumps({"authorization": "Bearer short"}),
    }

    def __init__(self):
        self.values = {}
        self.broken = False
        self.calls = 0

    def connect(self, host):
        assert host == "cache.vercel-infra.com"
        return FakeConnection(self, host)


class FakeConnection:
    def __init__(self, cache, host):
        self.cache, self.host = cache, host

    def request(self, method, address, body, headers):
        self.cache.calls += 1
        if self.cache.broken:
            raise ConnectionResetError
        assert headers["authorization"] == "Bearer short"
        start = "/base/v1/suspense-cache/"
        assert address.startswith(start)
        key = unquote(address.removeprefix(start))
        self.status, self.content = 200, b""
        if method == "POST":
            self.cache.values[key] = body, int(headers["x-vercel-revalidate"])
        elif key in self.cache.values:
            self.content = self.cache.values[key][0]
        else:
            self.status = 404

    def getresponse(self):
        answer = io.BytesIO(self.content)
        answer.status, answer.headers = self.status, {"x-vercel-cache-state": "fresh"}
        return answer

    def close(self):
        pass


@pytest.fixture
def cache(monkeypatch) -> FakeCache:
    fake = FakeCache()
    monkeypatch.setattr(shared, "_connect", fake.connect)
    monkeypatch.setattr(shared, "_connections", threading.local())
    monkeypatch.setattr(shared, "_access", None)
    monkeypatch.setattr(shared, "_failed", float("-inf"))
    shared.use(fake.HEADERS)
    return fake


def as_copy(monkeypatch, name):
    monkeypatch.setattr(shared, "COPY", name)


# Values that all copies can see


def test_shared_values(cache):
    assert shared.get("a/b c") is None
    assert shared.put("a/b c", {"x": [1, "é"]}, 90.4)
    assert shared.get("a/b c") == {"x": [1, "é"]}
    assert cache.values["a/b c"][1] == 90


def test_nothing_fails_without_the_cache(cache):
    cache.broken = True
    limit = Limit("test", 2, 60)
    assert [limit.take("me") for _ in range(3)] == [True, True, False]
    # Asked again only after a while, because waiting for it would slow down everything.
    assert cache.calls == 2 and not shared.is_there()


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"x-vercel-sc-host": "cache.vercel.com"},
        {**FakeCache.HEADERS, "x-vercel-sc-headers": "[1]"},
        # A made-up header must not send the server to another computer.
        {**FakeCache.HEADERS, "x-vercel-sc-host": "example.com"},
        {**FakeCache.HEADERS, "x-vercel-sc-host": "vercel.com.example.com"},
        {**FakeCache.HEADERS, "x-vercel-sc-host": "example.com/.vercel.com"},
        {**FakeCache.HEADERS, "x-vercel-sc-host": "example.com:80@a.vercel.com"},
        {**FakeCache.HEADERS, "x-vercel-sc-host": "169.254.169.254"},
    ],
)
def test_without_an_address_there_is_no_cache(monkeypatch, headers):
    monkeypatch.setattr(shared, "_access", None)
    shared.use(headers)
    assert not shared.is_there()
    assert shared.get("a") is None and not shared.put("a", 1, 60)


def test_the_log_says_when_values_cannot_be_shared(cache, monkeypatch, caplog):
    monkeypatch.setattr(shared, "_checked", False)
    shared.check()
    assert caplog.text == "" and cache.calls == 2
    shared.check()
    assert cache.calls == 2
    monkeypatch.setattr(shared, "_checked", False)
    monkeypatch.setattr(shared, "_access", None)
    shared.check()
    assert "cannot be shared" in caplog.text


def test_on_your_own_computer_the_headers_mean_nothing(client, monkeypatch):
    monkeypatch.setattr(shared, "_access", None)
    client.get("/api/limits", headers=FakeCache.HEADERS)
    assert not shared.is_there()


# Limits


def test_a_limit_slides(clock):  # noqa: F811
    clock(100 - time.time() % 100)
    limit = Limit("test", 4, 100)
    assert [limit.take("me") for _ in range(5)] == [True] * 4 + [False]
    assert limit.take("you")
    clock(100)
    assert limit.reached("me")
    clock(50)
    assert [limit.take("me") for _ in range(3)] == [True, True, False]
    clock(200)
    assert [limit.take("me") for _ in range(5)] == [True] * 4 + [False]


def test_many_requests_at_the_same_time_do_not_get_through():
    limit = Limit("test", 8, 300)
    with ThreadPoolExecutor(30) as pool:
        assert sum(pool.map(lambda _: limit.take("me"), range(200))) == 8


def test_copies_of_the_server_count_together(cache, monkeypatch):
    one, two = Limit("test", 5, 300), Limit("test", 5, 300)
    as_copy(monkeypatch, "one")
    assert all(one.take("me") for _ in range(3))
    as_copy(monkeypatch, "two")
    assert [two.take("me") for _ in range(4)] == [True, True, False, False]
    as_copy(monkeypatch, "one")
    assert not one.take("me")
    # Nobody can see in the cache who it is about.
    assert not any("me" in key.split("-") for key in cache.values)


def test_old_counts_are_forgotten(clock):  # noqa: F811
    limit = Limit("test", 1, 10)
    for number in range(9_999):
        limit.take(str(number))
    clock(30)
    limit.take("a")
    limit.take("b")
    assert len(limit._own) == 2


def test_passwords_cannot_be_guessed_all_at_once(server, monkeypatch):  # noqa: F811
    with ThreadPoolExecutor(20) as pool:
        answers = list(pool.map(lambda _: sign_in(server, password="wrong"), range(60)))
    statuses = [answer.status_code for answer in answers]
    assert statuses.count(403) == Attempts.PER_USER and statuses.count(429) == 52


def test_signing_in_does_not_use_up_the_tries(server):  # noqa: F811
    for _ in range(3 * Attempts.PER_USER):
        assert sign_in(server).status_code == 200


def test_logging_out_counts_on_all_copies(cache, monkeypatch):
    one, two = Ended(), Ended()
    now = int(time.time())
    session, other = (Session(name * 24, None, now, now) for name in "ab")
    assert session.id not in two
    one.add(session)
    monkeypatch.setattr(two, "AGAIN", 0)
    assert session.id in one and session.id in two
    assert other.id not in one and other.id not in two


# Memory and computing time


def test_work_waits_until_there_is_room():
    room, order = Room(100), []

    def work_with(name, size):
        with room.take(size):
            order.append(name)
            time.sleep(0.1)

    first = threading.Thread(target=work_with, args=("first", 80))
    first.start()
    time.sleep(0.03)
    second = threading.Thread(target=work_with, args=("second", 80))
    second.start()
    # A small task does not have to wait for the large one.
    work_with("small", 20)
    first.join()
    second.join()
    assert order == ["first", "small", "second"]


def test_a_busy_server_says_so(monkeypatch):
    monkeypatch.setattr(Room, "PATIENCE", 0.05)
    room = Room(100)
    with room.take(1000), pytest.raises(TooMuch) as refused, room.take(1):
        pass
    assert refused.value.status == 503
    with room.take(100):
        pass


def test_reading_waits_for_the_memory_that_the_header_announces(client, monkeypatch):
    taken = []
    original = Room.take
    monkeypatch.setattr(Room, "take", lambda room, size: taken.append(size) or original(room, size))
    # Compresses to almost nothing, but would need 80 MB.
    data = png(np.zeros((4000, 2000, 3), np.uint16))
    assert len(data) < 200_000
    assert client.post("/api/images", files={"file": ("a.png", data)}).status_code == 201
    assert taken[0] == imaging.memory_to_read(data) >= 80_000_000


def test_everybody_has_a_share_of_the_computing_time(server, monkeypatch):  # noqa: F811
    monkeypatch.setattr(main, "workshop", Workshop(700 * MEGABYTE))
    now = [0.0]

    def thread_time():
        now[0] += 25
        return now[0]

    monkeypatch.setattr(work.time, "thread_time", thread_time)
    admin = sign_in(server).json()
    statuses = [server.post("/api/samples/coins").status_code for _ in range(4)]
    assert statuses == [201, 201, 429, 429]
    refused = server.post("/api/samples/coins")
    assert "computing time" in refused.json()["detail"]
    # Somebody else can go on.
    student = {"username": "student", "password": "secret 11", "admin": False}
    assert server.post("/api/users", json=student).json()["id"] != admin["id"]
    sign_in(server, "student", "secret 11")
    assert server.post("/api/samples/coins").status_code == 201


def test_names_of_limits_differ():
    names = [
        value._name
        for owner in (main.attempts, main.codes, main.robots, main.workshop, main)
        for found in vars(owner).values()
        for value in (found if isinstance(found, tuple) else (found,))
        if isinstance(value, limits.Limit)
    ]
    assert len(names) == len(set(names)) == 15
