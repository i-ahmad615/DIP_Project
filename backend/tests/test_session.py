"""Sign-in with the class password."""

import pytest

from app import session


@pytest.fixture
def protected(client, monkeypatch):
    monkeypatch.setenv("ACCESS_PASSWORD", "correct horse")
    return client


def sign_in(client, password):
    return client.post("/api/session", json={"password": password})


def test_without_a_password_everything_is_open(client, monkeypatch):
    monkeypatch.delenv("ACCESS_PASSWORD", raising=False)
    assert client.get("/api/session").json() == {"needs_password": False, "signed_in": True}
    assert sign_in(client, "").status_code == 204
    assert client.post("/api/samples/coins").status_code == 201


def test_images_need_a_sign_in(protected):
    assert protected.get("/api/session").json() == {"needs_password": True, "signed_in": False}
    assert protected.post("/api/samples/coins").status_code == 401
    assert protected.get("/api/images/abc/view").status_code == 401
    assert protected.get("/api/limits").status_code == 200
    assert protected.get("/start/catalog.json").status_code == 200


def test_sign_in_and_out(protected):
    wrong = sign_in(protected, "wrong")
    assert wrong.status_code == 403
    assert wrong.json()["detail"] == "The password is not correct."
    assert protected.post("/api/samples/coins").status_code == 401

    right = sign_in(protected, "correct horse")
    assert right.status_code == 204
    assert "HttpOnly" in right.headers["set-cookie"]
    assert protected.get("/api/session").json()["signed_in"] is True
    assert protected.post("/api/samples/coins").status_code == 201

    protected.delete("/api/session")
    assert protected.post("/api/samples/coins").status_code == 401


def test_a_new_password_ends_old_sessions(protected, monkeypatch):
    sign_in(protected, "correct horse")
    monkeypatch.setenv("ACCESS_PASSWORD", "another")
    assert protected.post("/api/samples/coins").status_code == 401


@pytest.mark.parametrize("token", [None, "", ".", "abc", "9999999999.", "9999999999.00", "é.ü"])
def test_made_up_sessions_are_refused(protected, token):
    assert session.is_signed_in(token) is False


def test_sessions_expire(protected, monkeypatch):
    token = session.new_token()
    assert session.is_signed_in(token)
    now = session.time.time()
    monkeypatch.setattr(session.time, "time", lambda: now + session.LIFETIME + 1)
    assert not session.is_signed_in(token)
