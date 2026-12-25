"""The activity log, and the headers that every answer carries."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from app import activity as activity_module
from app import main, shared
from app.accounts import Attempts
from app.activity import GROUPS, KEPT, Activity, SharedActivity, browser_name, clean
from app.database import LocalDatabase, OnlineDatabase, Unavailable

from .conftest import png
from .test_accounts import PASSWORD, accounts, add, clock, fresh, server, sign_in  # noqa: F401
from .test_limits import as_copy, cache  # noqa: F401
from .test_signup import EMAIL, NAME, forget, join, mailbox  # noqa: F401

CHROME = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/143.0.0.0 Safari/537.36"
)


def entries(log, **filters):
    return log.page(1, 100, **filters)["entries"]


def short(log, **filters):
    """What happened, oldest first."""
    return [
        (entry["kind"], entry["person"], entry["target"], entry["detail"])
        for entry in reversed(entries(log, **filters))
    ]


# What is written down


def test_logins_are_written_down(server, fresh):  # noqa: F811
    server.headers["user-agent"] = CHROME
    sign_in(server, "ADMIN")
    server.delete("/api/session")
    sign_in(server)
    server.delete("/api/session?idle=true")
    for _ in range(Attempts.PER_USER + 2):
        sign_in(server, password="wrong")
    kinds = [kind for kind, *_ in short(fresh)]
    # Being blocked is written down once, however long somebody goes on.
    assert kinds == ["login", "logout", "login", "idle"] + ["failed"] * 8 + ["blocked"]
    newest = entries(fresh)[0]
    assert newest["person"] == "admin" and newest["address"] == "testclient"
    assert newest["browser"] == "Chrome 143, Windows"
    assert abs(newest["time"] / 1000 - activity_module.time.time()) < 60


def test_a_password_in_the_wrong_field_is_not_written_down(server, fresh, tmp_path):  # noqa: F811
    for typed in "my secret password", "Sara", "Someone@LGU.edu.pk", "Admin":
        details = {"email": typed, "password": "wrong"}
        assert server.post("/api/session", json=details).status_code == 403
    assert [person for _, person, *_ in short(fresh)] == ["", "", "someone@lgu.edu.pk", "admin"]
    assert b"my secret password" not in (tmp_path / "activity.db").read_bytes()


def test_changes_by_administrators_are_written_down(server, fresh):  # noqa: F811
    sign_in(server)
    path = f"/api/users/{add(server, 'Teacher', admin=True).json()['id']}"
    server.patch(path, json={"admin": False})
    server.patch(path, json={"admin": True, "password": "secret 22"})
    server.delete(path)
    server.delete(path)
    add(server, "x")
    teacher = "Teacher <teacher@lgu.edu.pk>"
    assert short(fresh, group="users") == [
        ("user_added", "admin", teacher, "As an administrator"),
        ("made_user", "admin", teacher, ""),
        ("password_set", "admin", teacher, ""),
        ("made_admin", "admin", teacher, ""),
        ("user_deleted", "admin", teacher, ""),
    ]


def test_signing_up_is_written_down(server, mailbox, fresh):  # noqa: F811
    join(server, mailbox)
    forget(server, EMAIL)
    person = f"{NAME} <{EMAIL}>"
    assert short(fresh) == [
        ("signup_code", person, "", ""), ("signup", person, "", ""), ("reset_code", person, "", ""),
    ]  # fmt: skip


def test_image_work_is_written_down(server, fresh, color):  # noqa: F811
    sign_in(server)
    server.post("/api/samples/coins")
    file = {"file": ("my private name.png", png(color))}
    image = server.post("/api/images", files=file).json()["id"]
    for operation, params in ("mean_filter", {"size": 7}), ("sobel", {}), ("mirror", {}):
        request = {"operation": operation, "image_id": image, "params": params}
        answer = server.post("/api/process", data={"request": json.dumps(request)})
        assert answer.status_code == 200, answer.text
    server.get(f"/api/images/{image}/download?format=png")
    found = short(fresh, group="images")
    assert [entry[:3] for entry in found[:2]] == [
        ("sample", "admin", "Coins"), ("upload", "admin", "PNG"),
    ]  # fmt: skip
    assert found[1][3].startswith("60 × 41 pixels, ")
    assert [entry[0] for entry in found[2:]] == ["technique"] * 3 + ["download"]
    assert found[2][2:] == ("Mean filter", "Kernel size: 7 px")
    assert not any("private" in "".join(entry) for entry in found)


def test_every_technique_describes_its_settings():
    for operation in main.OPERATIONS.values():
        text = operation.summarize(operation.read_params({}))
        assert "None" not in text and "{" not in text and len(text) < 200


def test_every_kind_belongs_to_one_group():
    kinds = [kind for group in GROUPS.values() for kind in group]
    source = Path(main.__file__).read_text()
    used = set(re.findall(r'_note(?:_work)?\(\w+, "(\w+)"', source)) | {"idle", "made_user"}
    assert len(kinds) == len(set(kinds)) and used <= set(kinds)
    assert set(kinds) - used <= {"logout", "made_admin", "opened", "cleared"}


def test_work_goes_on_when_the_log_cannot_be_written(server, monkeypatch, fresh):  # noqa: F811
    def fail(*_, **__):
        raise Unavailable("no connection")

    monkeypatch.setattr(fresh, "_save", fail)
    assert sign_in(server).status_code == 200
    assert server.post("/api/samples/coins").status_code == 201
    monkeypatch.setattr(fresh, "page", fail)
    answer = server.get("/api/activity")
    assert answer.status_code == 503 and "activity log" in answer.json()["detail"]


def test_a_job_that_fails_is_written_down(server, monkeypatch, fresh, caplog):  # noqa: F811
    done = []

    def fail():
        raise KeyError("something unexpected")

    monkeypatch.setattr(fresh, "keep", fail)
    monkeypatch.setattr(main.store, "forget_left", lambda: done.append(True))
    assert sign_in(server).status_code == 200
    assert server.get("/api/status").status_code == 200
    # The person notices nothing, and the job after it is done as well.
    assert len(done) == 2
    # Only once an hour, because this job runs after every answer.
    assert short(fresh, group="problems") == [
        ("job_failed", "Server", "Saving the activity log", "KeyError")
    ]
    [entry] = entries(fresh, group="problems")
    assert (entry["address"], entry["browser"]) == ("", "")
    assert "Saving the activity log has failed" in caplog.text


# Reading it


def test_pages(server, fresh):  # noqa: F811
    for number in range(57):
        fresh.add("login" if number % 2 else "sample", f"user{number:02}")
    sign_in(server)

    def show(**query):
        return server.get("/api/activity", params=query).json()

    first, last = show(page=1, size=25), show(page=3, size=25)
    assert first["total"] == 58 and len(first["entries"]) == 25 and len(last["entries"]) == 8
    everything = [entry for page in (1, 2, 3) for entry in show(page=page, size=25)["entries"]]
    assert len({entry["id"] for entry in everything}) == 58
    assert [entry["id"] for entry in everything] == sorted(
        (entry["id"] for entry in everything), reverse=True
    )
    # Behind the last page there is nothing, so the last one is shown.
    assert show(page=99, size=25) == last
    assert show(group="images", size=10)["total"] == 29
    assert show(search="USER07")["entries"][0]["person"] == "user07"
    assert show(search="user nobody") == {"total": 0, "page": 1, "entries": []}
    for wrong in {"size": 1000}, {"page": 0}, {"group": "x"}, {"search": "x" * 101}:
        assert server.get("/api/activity", params=wrong).status_code == 422


def test_an_empty_log(tmp_path):
    log = Activity(LocalDatabase(tmp_path / "new.db"))
    assert log.page(1, 25) == {"total": 0, "page": 1, "entries": []}


@pytest.mark.parametrize(
    "search",
    ["%", "_", "100%", "a_b", "\\", "'; DROP TABLE events; --", '" OR 1=1', "' UNION SELECT"],
)
def test_searching_takes_every_character_as_it_is(fresh, search):  # noqa: F811
    fresh.add("login", "nobody special", detail="axb 1000")
    assert entries(fresh, search=search) == []
    fresh.add("login", "somebody", detail=f"before {search} after")
    assert [entry["person"] for entry in entries(fresh, search=search)] == ["somebody"]
    assert len(entries(fresh)) == 2


def test_nothing_invisible_gets_into_the_log(fresh):  # noqa: F811
    fresh.add("login", "a\nfake line\x1b[2J\u202e\u200b end", agent="x\r\ny" * 500)
    [entry] = entries(fresh)
    assert entry["person"] == "a fake line [2J end"
    assert len(entry["browser"]) <= 80 and entry["browser"].isprintable()
    assert clean("x" * 5000) == "x" * 200


@pytest.mark.parametrize(
    "agent, name",
    [
        (CHROME, "Chrome 143, Windows"),
        (CHROME + " Edg/143.0.0.0", "Edge 143, Windows"),
        (
            "Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15 "
            "(KHTML, like Gecko) Version/26.1 Mobile/15E148 Safari/604.1",
            "Safari 26, iPhone",
        ),
        (
            "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/143.0.0.0 Mobile Safari/537.36",
            "Chrome 143, Android",
        ),
        (
            "Mozilla/5.0 (X11; Ubuntu; Linux x86_64; rv:146.0) Gecko/20100101 Firefox/146.0",
            "Firefox 146, Linux",
        ),
        ("curl/8.5.0", "curl/8.5.0"),
        ("", ""),
    ],
)
def test_browser_names(agent, name):
    assert browser_name(agent) == name


def test_old_entries_are_removed(fresh, monkeypatch, clock):  # noqa: F811
    monkeypatch.setitem(KEPT, "failures", 3)
    monkeypatch.setitem(KEPT, "images", 2)
    fresh.add("user_added", "admin", "somebody")
    for number in range(6):
        fresh.add("failed", f"f{number}")
        fresh.add("technique", f"t{number}")
    people = [person for _, person, *_ in short(fresh)]
    assert people == ["admin", "f3", "f4", "t4", "f5", "t5"]
    clock(activity_module.DAYS * 24 * 60 * 60 + 60)
    fresh.add("login", "later")
    assert [person for _, person, *_ in short(fresh)] == ["later"]


def test_clearing_the_log(server, fresh, tmp_path):  # noqa: F811
    server.headers["user-agent"] = CHROME
    sign_in(server)
    add(server, "Sara")
    server.delete("/api/session")
    # Neither strangers nor users can clear it.
    assert server.delete("/api/activity").status_code == 401
    sign_in(server, "Sara", "secret 11")
    assert server.delete("/api/activity").status_code == 403
    assert len(entries(fresh)) > 3

    sign_in(server)
    assert server.delete("/api/activity").status_code == 204
    [entry] = entries(fresh)
    assert (entry["kind"], entry["person"]) == ("cleared", "admin")
    assert (entry["address"], entry["browser"]) == ("testclient", "Chrome 143, Windows")
    # Nothing of it is left in the file, and the accounts are still there.
    assert b"sara" not in (tmp_path / "activity.db").read_bytes().lower()
    assert len(server.get("/api/users").json()) == 2

    server.post("/api/samples/coins")
    assert [kind for kind, *_ in short(fresh)] == ["cleared", "sample"]
    server.delete("/api/activity")
    assert [kind for kind, *_ in short(fresh)] == ["cleared"]


def test_a_log_that_cannot_be_cleared(server, monkeypatch, fresh):  # noqa: F811
    sign_in(server)

    def fail(*_, **__):
        raise Unavailable("no connection")

    with monkeypatch.context() as patch:
        patch.setattr(fresh._database, "change", fail)
        answer = server.delete("/api/activity")
    assert answer.status_code == 503 and "activity log" in answer.json()["detail"]
    assert [kind for kind, *_ in short(fresh)] == ["login"]


def test_an_empty_log_can_be_cleared(tmp_path):
    log = Activity(LocalDatabase(tmp_path / "new.db"))
    log.clear("admin")
    assert [kind for kind, *_ in short(log)] == ["cleared"]


# Online


@pytest.fixture
def online(tmp_path, cache, monkeypatch):  # noqa: F811
    """Makes copies of the server that share a file and the cache."""
    path = tmp_path / "online.db"

    def copy(name):
        as_copy(monkeypatch, name)
        return SharedActivity(LocalDatabase(path))

    copy.path = path
    return copy


def saved(online):
    return [person for _, person, *_ in short(Activity(LocalDatabase(online.path)))]


def test_online_entries_are_shared_first_and_saved_together(online, clock):  # noqa: F811
    one, two = online("00"), online("01")
    one.add("login", "first")
    clock(1)
    two.add("login", "second")
    one.keep()
    two.keep()
    assert not online.path.exists()
    # Every copy shows all of them, also one that has just started.
    for log in one, two, online("02"):
        assert [person for _, person, *_ in short(log)] == ["first", "second"]

    clock(SharedActivity.SAVE_AFTER + 1)
    one.add("login", "third")
    one.keep()
    assert saved(online) == ["first", "second", "third"]
    assert all(not shared.get(one._address(place)) for place in range(one.PLACES))
    assert [person for _, person, *_ in short(two)] == ["first", "second", "third"]


def test_entries_of_a_copy_that_stopped_are_not_lost(online, clock):  # noqa: F811
    one = online("00")
    one.add("technique", "worker")
    one.close()
    clock(SharedActivity.SAVE_AFTER + 1)
    online("05").keep()
    assert saved(online) == ["worker"]


def test_copies_that_write_at_the_same_time_repeat_it(online, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(activity_module.time, "monotonic", lambda: now[0])
    one, two = online("00"), online("04")
    assert one._place == two._place
    one.add("login", "first")
    one.keep()
    # The second copy did not see this and replaces it.
    shared.put(one._address(0), [], 60)
    two.add("login", "second")
    two.keep()
    now[0] += 30
    one.keep()
    assert {person for _, person, *_ in short(online("02"))} == {"first", "second"}
    now[0] += 60
    one.keep()
    assert one._own == {}


def test_without_the_cache_everything_is_still_saved(online, cache, clock):  # noqa: F811
    cache.broken = True
    log = online("00")
    log.add("login", "alone")
    log.keep()
    assert [person for _, person, *_ in short(log)] == ["alone"]
    clock(SharedActivity.SAVE_AFTER + 1)
    log.keep()
    assert saved(online) == ["alone"] and log._own == {}


def people(log):
    return [person for _, person, *_ in short(log)]


def test_clearing_covers_what_is_not_saved_yet(online, clock):  # noqa: F811
    one, two = online("00"), online("01")
    one.add("login", "saved")
    one.keep()
    clock(SharedActivity.SAVE_AFTER + 1)
    one.keep()
    one.add("login", "shared")
    one.keep()
    clock(1)
    two.add("technique", "only known to two")
    assert people(two) == ["saved", "shared", "only known to two"]

    clock(1)
    one.clear("admin")
    # At once on every copy, also on one that has just started.
    for log in one, two, online("02"):
        assert people(log) == ["admin"]
    clock(1)
    two.add("login", "later")
    two.keep()
    assert people(one) == people(two) == ["admin", "later"]

    # The second copy still passes on its old entry, which must not come back.
    clock(SharedActivity.SAVE_AFTER + 1)
    two._looked_at = float("-inf")
    two.keep()
    assert saved(online) == ["admin", "later"]
    assert all(not shared.get(one._address(place)) for place in range(one.PLACES))
    assert people(one) == people(two) == ["admin", "later"]


def test_clearing_without_the_cache(online, cache, clock):  # noqa: F811
    cache.broken = True
    one, two = online("00"), online("01")
    two.add("login", "old")
    clock(1)
    one.clear("admin")
    assert people(one) == people(two) == saved(online) == ["admin"]
    clock(SharedActivity.SAVE_AFTER + 1)
    two.add("login", "new")
    two.keep()
    assert saved(online) == ["admin", "new"] and two._own == {}


def test_clearing_reaches_copies_with_an_older_file(cache, monkeypatch):  # noqa: F811
    """Each copy of the server works with its own copy of the file for a few seconds."""

    class File:
        content, downloads = None, 0

        def download(self):
            self.downloads += 1
            return self.content

        def upload(self, data, version):
            assert version == (self.content and self.content[1])
            self.content = data, str(int(version or 0) + 1)
            return self.content[1]

    file = File()
    one, two = SharedActivity(OnlineDatabase(file)), SharedActivity(OnlineDatabase(file))
    one._save([one._event("login", "old", "", "", "", "")])
    assert people(one) == people(two) == ["old"]
    one.clear("admin")
    before = file.downloads
    assert people(two) == ["admin"] and file.downloads == before + 1
    # From now on, it does not need the newest file each time anymore.
    assert people(two) == ["admin"] and file.downloads == before + 1

    # If the store does not answer, the copy at least does not show what was deleted.
    two.clear("somebody else")
    monkeypatch.setattr(file, "download", lambda: (_ for _ in ()).throw(Unavailable("no")))
    assert people(one) == []


def test_the_log_has_its_own_part_of_the_saves(online, clock):  # noqa: F811
    log, saves = online("00"), 0
    original = log._save

    def count(events):
        nonlocal saves
        original(events)
        saves += 1

    log._save = count
    for _ in range(30 * 24):
        log.add("login", "busy")
        clock(60 * 60)
        log._wait_until = 0
        log.keep()
    assert 350 < saves <= 400
    # What could not be saved in time is only late.
    assert len(entries(log)) == 100 and log.page(1, 25)["total"] == 30 * 24


def test_the_file_depends_on_the_environment(monkeypatch):
    names = []
    monkeypatch.setattr(activity_module, "BlobFile", names.append)
    monkeypatch.setattr(activity_module, "OnlineDatabase", lambda file: None)
    monkeypatch.setenv("VERCEL", "1")
    for environment in "production", "preview":
        monkeypatch.setenv("VERCEL_ENV", environment)
        activity_module.from_environment()
    assert names == ["activity.db", "activity-preview.db"]


# Headers


def test_every_answer_is_protected(server):  # noqa: F811
    refused = server.get("/api/users")
    sign_in(server)
    image = server.post("/api/samples/coins").json()["id"]
    answers = [
        refused,
        server.get("/api/users"),
        server.get("/api/nothing"),
        server.get("/api/images/x/view"),
        server.get(f"/api/images/{image}/view"),
        server.get(f"/api/images/{image}/download?format=png"),
    ]
    for answer in answers:
        assert answer.headers["x-content-type-options"] == "nosniff"
        assert answer.headers["x-frame-options"] == "DENY"
        assert answer.headers["content-security-policy"].startswith("default-src 'none'")
    assert refused.headers["cache-control"] == "no-store"
    assert answers[1].headers["cache-control"] == "no-store"
    cookie = sign_in(server).headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie


def test_online_nobody_can_read_the_documentation(client):
    assert client.get("/api/openapi.json").status_code == 200
    program = "from app import main; print(sorted(route.path for route in main.api.routes))"
    done = subprocess.run(
        [sys.executable, "-c", program],
        env={**os.environ, "VERCEL": "1"},
        cwd=Path(main.__file__).parents[1],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "/session" in done.stdout
    assert not any(word in done.stdout for word in ("docs", "openapi", "redoc"))


def test_the_interface_is_protected_as_well():
    content = json.loads((Path(main.__file__).parents[1] / "vercel.json").read_text())
    [rule] = [rule for rule in content["headers"] if "api" in rule["source"]]
    headers = {header["key"]: header["value"] for header in rule["headers"]}
    policy = headers["Content-Security-Policy"]
    assert "script-src 'self'" in policy and "frame-ancestors 'none'" in policy
    assert "unsafe-eval" not in policy and "script-src 'self' 'unsafe-inline'" not in policy
    assert headers["X-Content-Type-Options"] == "nosniff"
