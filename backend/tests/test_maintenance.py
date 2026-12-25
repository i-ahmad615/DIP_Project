"""Closing the site for a while, so that only administrators can use it."""

import pytest

from app import main, maintenance, shared
from app.accounts import AccountError

from .test_accounts import (  # noqa: F401
    PASSWORD, accounts, add, blob_store, fresh, server, server_copy, sign_in,
)  # fmt: skip
from .test_limits import cache  # noqa: F401


def switch(client, on: bool):
    return client.put("/api/maintenance", json={"on": on})


@pytest.fixture
def closed(server):  # noqa: F811
    """There is a student, and the administrator has closed the site."""
    sign_in(server)
    add(server, "Sara Khan")
    add(server, "Second Admin", admin=True)
    assert switch(server, True).json() == {"maintenance": True}
    return server


def test_only_administrators_can_use_the_closed_site(closed):
    assert closed.post("/api/samples/coins").status_code == 201
    assert closed.get("/api/users").status_code == 200
    refused = sign_in(closed, "Sara Khan", "secret 11")
    assert refused.status_code == 503 and "set-cookie" not in refused.headers
    assert refused.json() == {"detail": maintenance.TEXT, "maintenance": True}
    assert closed.post("/api/samples/coins").status_code == 401
    # Somebody else must not learn from the answer whether a password was right.
    assert sign_in(closed, "Sara Khan", "wrong one").status_code == 403
    assert sign_in(closed, "Second Admin", "secret 11").status_code == 200
    assert closed.post("/api/samples/coins").status_code == 201


def test_a_student_goes_on_afterwards(server):  # noqa: F811
    sign_in(server)
    add(server, "Sara Khan")
    admin = dict(server.cookies)
    sign_in(server, "Sara Khan", "secret 11")
    student = dict(server.cookies)

    def ask(cookies, method, path, **details):
        server.cookies.clear()
        server.cookies.update(cookies)
        return server.request(method, path, **details)

    assert ask(student, "POST", "/api/samples/coins").status_code == 201
    ask(admin, "PUT", "/api/maintenance", json={"on": True})
    for method, path in [
        ("POST", "/api/samples/coins"), ("PATCH", "/api/account"), ("DELETE", "/api/images"),
        ("GET", "/api/users"), ("PUT", "/api/maintenance"), ("GET", "/api/something"),
    ]:  # fmt: skip
        answer = ask(student, method, path)
        assert answer.status_code == 503 and answer.json()["maintenance"], path
        assert answer.headers["retry-after"] and answer.headers["cache-control"] == "no-store"
    session = ask(student, "GET", "/api/session").json()
    assert session["maintenance"] and session["user"]["name"] == "Sara Khan"
    ask(admin, "PUT", "/api/maintenance", json={"on": False})
    assert ask(student, "POST", "/api/samples/coins").status_code == 201


def test_students_can_log_out_of_the_closed_site(server):  # noqa: F811
    sign_in(server)
    add(server, "Sara Khan")
    sign_in(server, "Sara Khan", "secret 11")
    main.accounts.maintenance.tell(True)
    assert server.delete("/api/session").status_code == 204
    main.accounts.maintenance.tell(False)
    assert server.post("/api/samples/coins").status_code == 401


def test_nobody_signs_up_on_the_closed_site(closed):
    closed.cookies.clear()
    proof = {"puzzle": "", "answers": []}
    details = {"name": "New One", "email": "new@lgu.edu.pk", "proof": proof}
    assert closed.post("/api/signup", json=details).status_code == 503
    details = {"ticket": "", "code": "123456", "password": "secret 11"}
    assert closed.post("/api/signup/confirm", json=details).status_code == 503


def test_everybody_can_ask_whether_it_is_closed(closed, client, monkeypatch):
    closed.cookies.clear()
    assert closed.get("/api/session").json()["maintenance"] is True
    answer = closed.get("/api/status")
    assert answer.json() == {"maintenance": True} and "set-cookie" not in answer.headers
    monkeypatch.setattr(main, "accounts", None)
    assert client.get("/api/status").json() == {"maintenance": False}


def test_only_administrators_can_switch(server):  # noqa: F811
    assert switch(server, True).status_code == 401
    sign_in(server)
    student = add(server, "Sara Khan").json()
    sign_in(server, "Sara Khan", "secret 11")
    assert switch(server, True).status_code == 403
    # Also when the rights were taken away a moment ago.
    with pytest.raises(AccountError):
        main.accounts.close_site(main.accounts.sign_in(student["email"], "secret 11"), True)
    assert server.get("/api/status").json() == {"maintenance": False}


def test_switching_is_written_down_once(closed, fresh):  # noqa: F811
    switch(closed, True)
    switch(closed, False)
    switch(closed, False)
    kinds = [entry["kind"] for entry in fresh.page(1, 25)["entries"]]
    assert [kind for kind in kinds if kind in ("closed", "opened")] == ["opened", "closed"]


def test_it_lasts(blob_store, monkeypatch):  # noqa: F811
    """The switch is saved online, and setting it again does not use up another save."""
    one = server_copy()
    admin = one.sign_in("admin", PASSWORD)
    assert one.close_site(admin, True)
    before = blob_store.data
    assert not one.close_site(admin, True)
    assert blob_store.data == before
    assert server_copy().maintenance.is_on()


def test_other_copies_of_the_server_hear_of_it(blob_store, cache, monkeypatch):  # noqa: F811
    now = [maintenance.time.monotonic()]
    monkeypatch.setattr(maintenance.time, "monotonic", lambda: now[0])
    one, two = server_copy(), server_copy()
    admin = one.sign_in("admin", PASSWORD)
    assert not two.maintenance.is_on()
    one.close_site(admin, True)
    assert one.maintenance.is_on() and not two.maintenance.is_on()
    calls = len(blob_store.calls)
    now[0] += maintenance.AGAIN
    assert two.maintenance.is_on() and len(blob_store.calls) == calls
    one.close_site(admin, False)
    now[0] += maintenance.AGAIN
    assert not two.maintenance.is_on()


def test_a_preview_does_not_close_the_real_site():
    assert maintenance.KEY == "maintenance-local"
    assert shared.get(maintenance.KEY) is None
