"""Signing in, managing users, and keeping the SQLite file online."""

import io
import json
import urllib.error
import urllib.parse
from email.message import Message

import pytest

from app import accounts as accounts_module
from app import database, main, passwords, sessions
from app.accounts import AccountError, Accounts, Attempts
from app.activity import Activity
from app.database import BlobFile, LocalDatabase, OnlineDatabase, Unavailable
from app.limits import Limit

PASSWORD = "first password"
SIGNED_OUT = {
    "accounts": True, "emails": False, "maintenance": False, "user": None, "idle_minutes": 60,
    "seconds_left": None,
}  # fmt: skip


@pytest.fixture(autouse=True)
def fresh(monkeypatch, tmp_path):
    """Nobody has tried anything yet, and nothing was written down."""
    monkeypatch.setattr(main, "attempts", Attempts())
    monkeypatch.setattr(main, "blocked", Limit("login-blocked", 1, Attempts.WINDOW))
    monkeypatch.setattr(main, "own_changes", Limit("own-changes", 10, 24 * 60 * 60))
    monkeypatch.setattr(main, "failed_jobs", Limit("failed-jobs", 1, 60 * 60))
    log = Activity(LocalDatabase(tmp_path / "activity.db"))
    monkeypatch.setattr(main, "activity", log)
    return log


@pytest.fixture
def accounts(tmp_path) -> Accounts:
    return Accounts(LocalDatabase(tmp_path / "accounts.db"), PASSWORD)


@pytest.fixture
def server(client, accounts, monkeypatch):
    monkeypatch.setattr(main, "accounts", accounts)
    return client


def address(name: str) -> str:
    """The email address of somebody with this name, except for "admin", who has none."""
    if name.casefold() == "admin" or "@" in name:
        return name
    return f"{name.replace(' ', '.').lower()}@lgu.edu.pk"


def sign_in(client, name="admin", password=PASSWORD):
    client.cookies.clear()
    details = {"email": address(name), "password": password}
    return client.post("/api/session", json=details)


def add(client, name, password="secret 11", admin=False, email=None):
    details = {"name": name, "email": email or address(name), "password": password, "admin": admin}
    return client.post("/api/users", json=details)


# Signing in


def test_without_accounts_everything_is_open(client, monkeypatch):
    monkeypatch.setattr(main, "accounts", None)
    session = {"accounts": False, "emails": False, "maintenance": False, "user": None}
    assert client.get("/api/session").json() == session
    assert client.post("/api/samples/coins").status_code == 201
    assert client.get("/api/users").status_code == 403


def test_images_need_a_sign_in(server):
    assert server.get("/api/session").json() == SIGNED_OUT
    assert server.post("/api/samples/coins").status_code == 401
    assert server.get("/api/images/abc/view").status_code == 401
    assert server.get("/api/users").status_code == 401
    assert server.get("/api/limits").status_code == 200
    assert server.get("/start/catalog.json").status_code == 200


def test_sign_in_and_out(server):
    wrong = sign_in(server, password="wrong")
    assert wrong.status_code == 403
    text = "The email address or password is not correct."
    assert sign_in(server, "nobody@lgu.edu.pk").json()["detail"] == text
    # A hint for people who type something else, and the same one for "admin".
    assert wrong.json()["detail"] == f"{text} Log in with your email address."
    for name in "", "Fa-23/BSCS/085":
        answer = server.post("/api/session", json={"email": name, "password": "wrong"})
        assert answer.json() == wrong.json()
    assert server.post("/api/samples/coins").status_code == 401

    details = {"email": " Admin ", "password": PASSWORD}
    right = server.post("/api/session", json=details)
    assert right.status_code == 200
    assert right.json()["name"] == "admin" and right.json()["admin"] is True
    assert right.json()["email"] is None
    assert "password" not in right.json()
    assert "HttpOnly" in right.headers["set-cookie"]
    assert server.get("/api/session").json()["user"]["name"] == "admin"
    assert server.post("/api/samples/coins").status_code == 201

    server.delete("/api/session")
    assert server.post("/api/samples/coins").status_code == 401


def test_guessing_is_slowed_down(server):
    for _ in range(Attempts.PER_USER):
        assert sign_in(server, password="wrong").status_code == 403
    assert sign_in(server).status_code == 429
    # Others at the same address can still sign in.
    assert sign_in(server, "someone").status_code == 403


@pytest.mark.parametrize(
    "token",
    [None, "", ".", "abc", f"1.{'0' * 24}.1.9999999999.00.00", "1.9999999999.", "é.ü", "a.b.c.d.e.f"],
)
def test_made_up_sessions_are_refused(accounts, token):
    accounts.sign_in("admin", PASSWORD)
    assert accounts.user_of(token) is None


def test_changed_sessions_are_refused(accounts):
    admin = accounts.sign_in("admin", PASSWORD)
    student = accounts.add(admin, "student", "student@lgu.edu.pk", "secret 11", False)
    mine, theirs = accounts.new_token(student), accounts.new_token(admin)
    assert accounts.user_of(mine) == student
    assert accounts.user_of(theirs.rpartition(".")[0] + "." + mine.rpartition(".")[2]) is None


@pytest.fixture
def clock(monkeypatch):
    """Call it with some seconds to let the time go on."""
    now = [accounts_module.time.time()]
    monkeypatch.setattr(accounts_module.time, "time", lambda: now[0])

    def go_on(seconds):
        now[0] += seconds

    return go_on


def test_unused_sessions_expire(server, clock):
    sign_in(server)
    clock(sessions.IDLE)
    assert server.post("/api/samples/coins").status_code == 201
    # Only the interface knows whether somebody is there. So a request is not enough.
    clock(sessions.REPORT + 1)
    assert server.post("/api/samples/coins").status_code == 401
    assert server.get("/api/session").json() == SIGNED_OUT


def test_used_sessions_go_on_until_the_longest_time(server, clock):
    sign_in(server)
    first = server.get("/api/session").json()
    assert first["idle_minutes"] == 60 and first["seconds_left"] == sessions.LONGEST
    for _ in range(sessions.LONGEST // sessions.IDLE - 1):
        clock(sessions.IDLE)
        assert server.get("/api/session").json()["user"]["name"] == "admin"
    clock(sessions.IDLE - 10)
    last = server.get("/api/session")
    assert last.json()["seconds_left"] == 10
    assert "Max-Age=10;" in last.headers["set-cookie"]
    clock(11)
    assert server.post("/api/samples/coins").status_code == 401


def test_the_time_limit_can_be_changed(monkeypatch):
    for text, minutes in ("", 60), ("30", 30), ("1", 5), ("99999", 1440), ("soon", 60):
        monkeypatch.setenv("SESSION_MINUTES", text)
        assert sessions._minutes() == minutes


def test_a_copy_of_the_cookie_ends_with_the_session(server):
    sign_in(server)
    stolen = server.cookies["session"]
    server.get("/api/session")
    renewed = server.cookies["session"]
    assert server.delete("/api/session").status_code == 204
    for token in stolen, renewed:
        assert main.accounts.user_of(token) is None
    # Others sessions of the same person go on.
    sign_in(server)
    other = server.cookies["session"]
    sign_in(server)
    server.delete("/api/session")
    assert main.accounts.user_of(other)


def test_logging_out_works_when_the_accounts_cannot_be_reached(server, monkeypatch):
    sign_in(server)

    def fail(_):
        raise Unavailable("no connection")

    monkeypatch.setattr(main.accounts, "session_of", fail)
    answer = server.delete("/api/session")
    assert answer.status_code == 204 and 'session=""' in answer.headers["set-cookie"]


def test_sessions_of_older_versions_are_over(accounts):
    accounts.sign_in("admin", PASSWORD)
    content = f"1.9999999999.{'0' * 16}"
    token = f"{content}.{accounts_module._sign(accounts.key(), content)}"
    assert accounts.user_of(token) is None


def test_passwords_cannot_be_read_from_the_file(accounts, tmp_path):
    accounts.sign_in("admin", PASSWORD)
    content = (tmp_path / "accounts.db").read_bytes()
    assert content.startswith(b"SQLite format 3")
    assert PASSWORD.encode() not in content
    assert (tmp_path / "accounts.db").stat().st_mode & 0o077 == 0


# The first administrator


def test_the_first_password_works_only_until_it_is_changed(accounts, tmp_path):
    admin = accounts.sign_in("admin", PASSWORD)
    accounts.update(admin, admin.id, password="another one")
    assert accounts.sign_in("admin", PASSWORD) is None
    assert accounts.sign_in("admin", "another one")

    # A new ADMIN_PASSWORD helps when the password is forgotten, also just once.
    later = Accounts(LocalDatabase(tmp_path / "accounts.db"), "rescue me")
    rescued = later.sign_in("admin", "rescue me")
    assert rescued.admin and rescued.id == admin.id
    assert later.sign_in("admin", "another one") is None
    other = later.add(rescued, "other", "other@lgu.edu.pk", "secret 11", True)
    later.remove(other, rescued.id)
    assert later.sign_in("admin", "rescue me") is None

    # It even brings the account back when somebody deleted it.
    last = Accounts(LocalDatabase(tmp_path / "accounts.db"), "rescue me again")
    again = last.sign_in("admin", "rescue me again")
    assert again.admin and again.id > other.id


def test_the_first_administrator_can_get_an_email_address(server, accounts, tmp_path):
    admin = sign_in(server).json()
    path = f"/api/users/{admin['id']}"
    add(server, "Sara Khan")
    for email in "sara@gmail", "", "sara.khan@lgu.edu.pk":
        assert server.patch(path, json={"email": email}).status_code in (409, 422)
    assert server.patch(path, json={"email": " Boss@LGU.edu.pk"}).json()["email"] == "boss@lgu.edu.pk"
    assert server.patch(path, json={"email": "x@lgu.edu.pk"}).status_code == 409
    # From now on it is an account like all others.
    assert sign_in(server, "admin").status_code == 403
    assert sign_in(server, "boss@lgu.edu.pk").json()["id"] == admin["id"]
    # But a new ADMIN_PASSWORD still helps.
    later = Accounts(LocalDatabase(tmp_path / "accounts.db"), "rescue me")
    assert later.sign_in("admin", "rescue me").id == admin["id"]
    assert later.sign_in("admin", "rescue me") is None
    assert later.sign_in("boss@lgu.edu.pk", "rescue me").admin


def test_a_student_named_admin_is_nobody_special(server):
    sign_in(server)
    student = add(server, "admin", email="student@lgu.edu.pk").json()
    assert student["name"] == "admin" and student["admin"] is False
    assert sign_in(server).json()["id"] != student["id"]
    assert sign_in(server, password="secret 11").status_code == 403


def test_accounts_stay_without_the_variable(accounts, tmp_path):
    accounts.sign_in("admin", PASSWORD)
    later = Accounts(LocalDatabase(tmp_path / "accounts.db"), "")
    assert later.sign_in("admin", PASSWORD)
    assert later.sign_in("admin", "") is None


def test_nobody_gets_in_when_the_first_password_is_missing(client, tmp_path, monkeypatch):
    empty = Accounts(LocalDatabase(tmp_path / "accounts.db"), "")
    monkeypatch.setattr(main, "accounts", empty)
    for _ in range(2):
        response = sign_in(client, password="")
        assert response.status_code == 503
        assert "ADMIN_PASSWORD" in response.json()["detail"]


# Managing users


def test_add_users(server):
    sign_in(server)
    added = add(server, "  Sara   Khan ", email=" Sara1@LGU.edu.pk ")
    assert added.status_code == 201
    user = added.json()
    assert (user["name"], user["email"], user["admin"]) == ("Sara Khan", "sara1@lgu.edu.pk", False)
    assert add(server, "instructor", admin=True).json()["admin"] is True

    # Several people can have the same name, but not the same email address.
    assert add(server, "Sara Khan", email="sara2@lgu.edu.pk").status_code == 201
    again = add(server, "Somebody else", email="SARA1@lgu.edu.pk")
    assert again.status_code == 409
    assert again.json()["detail"] == "There is an account with this email address already."
    names = [(user["name"], user["email"]) for user in server.get("/api/users").json()]
    assert names == [
        ("admin", None), ("instructor", "instructor@lgu.edu.pk"),
        ("Sara Khan", "sara1@lgu.edu.pk"), ("Sara Khan", "sara2@lgu.edu.pk"),
    ]  # fmt: skip

    assert sign_in(server, "Sara1@lgu.EDU.pk", "secret 11").json()["id"] == user["id"]
    assert server.post("/api/samples/coins").status_code == 201
    for name in "Sara Khan", "sara khan", "sara1", str(user["id"]):
        details = {"email": name, "password": "secret 11"}
        assert server.post("/api/session", json=details).status_code == 403


@pytest.mark.parametrize("name", ["", "a", "x" * 61, "<b>", "-dash", "a <b@lgu.edu.pk>", "1st", "a\u202eb"])
def test_names_are_checked(server, name):
    sign_in(server)
    answer = add(server, name, email="student@lgu.edu.pk")
    assert answer.status_code == 422 and "A name has 2 to 60" in answer.json()["detail"]


@pytest.mark.parametrize("name", ["Li", "Anne-Marie O’Neil Jr.", "D'Souza", "عائشہ ریاض", "José", "Sara Khan 2"])
def test_names_of_all_languages_are_fine(server, name):
    sign_in(server)
    assert add(server, name, email="student@lgu.edu.pk").json()["name"] == name


@pytest.mark.parametrize("email", ["", "student", "student@gmail", "a b@lgu.edu.pk", "a@b@gmail.com"])
def test_added_users_need_a_complete_address(server, email):
    sign_in(server)
    details = {"name": "Sara", "email": email, "password": "secret 11"}
    answer = server.post("/api/users", json=details)
    assert answer.status_code == 422 and "complete email address" in answer.json()["detail"]


@pytest.mark.parametrize("email", ["sara.khan@gmail.com", "o'neil@example.co.uk", "sara@lgu.edu.pk"])
def test_users_of_all_providers_can_be_added(server, email):
    sign_in(server)
    assert add(server, "Sara", email=email).json()["email"] == email
    assert sign_in(server, email.upper(), "secret 11").json()["admin"] is False


def test_pages_from_before_an_update_are_told_to_load_again(server):
    answer = server.post("/api/session", json={"username": "admin", "password": PASSWORD})
    assert answer.status_code == 422 and "Load it again" in answer.json()["detail"]
    assert PASSWORD not in answer.text


@pytest.mark.parametrize("password", ["", "1234567", "x" * 201, "student1", "Password123", "ababababab"])
def test_passwords_are_checked(server, password):
    sign_in(server)
    answer = add(server, "student", password)
    assert answer.status_code == 422
    assert isinstance(answer.json()["detail"], str)


@pytest.mark.parametrize("password", ["Sara Khan", "sarakhan", "SARA_KHAN", "s.khan.12", "skhan12@lgu.edu.pk"])
def test_the_name_and_the_email_address_are_no_passwords(server, password):
    sign_in(server)
    email = "skhan12@lgu.edu.pk"
    assert add(server, "Sara Khan", password, email=email).status_code == 422
    student = add(server, "Sara Khan", email=email).json()
    changed = server.patch(f"/api/users/{student['id']}", json={"password": password})
    assert changed.status_code == 422 and "name or email" in changed.json()["detail"]


def test_only_administrators_manage_users(server):
    sign_in(server)
    student = add(server, "student").json()
    sign_in(server, "student", "secret 11")
    for answer in (
        server.get("/api/users"),
        add(server, "friend"),
        server.patch(f"/api/users/{student['id']}", json={"admin": True}),
        server.delete("/api/users/1"),
        server.get("/api/activity"),
    ):
        assert answer.status_code == 403
        assert answer.json()["detail"] == "Only administrators can do this."


def test_make_and_unmake_administrators(server):
    sign_in(server)
    path = f"/api/users/{add(server, 'teacher').json()['id']}"
    assert server.patch(path, json={"admin": True}).json()["admin"] is True
    sign_in(server, "teacher", "secret 11")
    assert add(server, "student").status_code == 201
    sign_in(server)
    assert server.patch(path, json={"admin": False}).json()["admin"] is False
    sign_in(server, "teacher", "secret 11")
    assert add(server, "another").status_code == 403


def test_there_is_always_an_administrator(server):
    admin = sign_in(server).json()
    path = f"/api/users/{admin['id']}"
    assert server.patch(path, json={"admin": False}).status_code == 422
    assert server.delete(path).status_code == 422
    assert server.get("/api/users").json() == [admin]


def test_a_new_password_ends_the_sessions_of_that_user(server, accounts):
    sign_in(server)
    student = add(server, "student").json()
    token = accounts.new_token(accounts.sign_in("student@lgu.edu.pk", "secret 11"))
    assert server.patch(f"/api/users/{student['id']}", json={"password": "secret 22"}).is_success
    assert accounts.user_of(token) is None
    assert accounts.sign_in("student@lgu.edu.pk", "secret 11") is None
    assert accounts.sign_in("student@lgu.edu.pk", "secret 22")


def test_changing_the_own_password_keeps_this_session(server):
    admin = sign_in(server).json()
    old = server.cookies["session"]
    assert server.patch(f"/api/users/{admin['id']}", json={"password": "secret 22"}).is_success
    assert server.get("/api/users").status_code == 200
    server.cookies.set("session", old)
    assert main.accounts.user_of(old) is None


def test_deleted_users_are_out(server, accounts):
    sign_in(server)
    student = add(server, "student").json()
    token = accounts.new_token(accounts.sign_in("student@lgu.edu.pk", "secret 11"))
    assert server.delete(f"/api/users/{student['id']}").status_code == 204
    assert accounts.user_of(token) is None
    assert accounts.sign_in("student@lgu.edu.pk", "secret 11") is None
    assert server.patch(f"/api/users/{student['id']}", json={"admin": True}).status_code == 404


# The own account


def profile(client, name, password="secret 11"):
    """Somebody who is signed in, and the answer to that."""
    sign_in(client)
    add(client, name, password)
    return sign_in(client, name, password).json()


def set_password(client, current, password):
    details = {"current": current, "password": password}
    return client.post("/api/account/password", json=details)


def test_change_the_own_name(server, fresh):
    me = profile(server, "Sara")
    changed = server.patch("/api/account", json={"name": "  Sara  Khan "})
    assert changed.json() == {**me, "name": "Sara Khan"}
    assert server.get("/api/session").json()["user"]["name"] == "Sara Khan"
    for name in "", "x", "<b>", "x" * 61:
        assert server.patch("/api/account", json={"name": name}).status_code == 422
    # Nothing else can be changed that way.
    more = {"name": "Sara Khan", "admin": True, "email": "x@lgu.edu.pk", "id": 1}
    assert server.patch("/api/account", json=more).json() == {**me, "name": "Sara Khan"}
    assert sign_in(server, "Sara", "secret 11").json()["name"] == "Sara Khan"
    entry = fresh.page(1, 10, "users")["entries"][0]
    assert (entry["kind"], entry["person"], entry["target"]) == (
        "renamed", "Sara <sara@lgu.edu.pk>", "Sara Khan",
    )  # fmt: skip


def test_change_the_own_password(server, accounts, fresh):
    profile(server, "Sara")
    elsewhere = accounts.new_token(accounts.sign_in(address("Sara"), "secret 11"))
    refused = set_password(server, "wrong", "secret 22")
    assert refused.status_code == 422
    assert refused.json()["detail"] == "Your current password is not correct."
    for password in "short", "password123", "sara@lgu.edu.pk":
        assert set_password(server, "secret 11", password).status_code == 422
    assert accounts.user_of(elsewhere)

    assert set_password(server, "secret 11", "secret 22").status_code == 200
    # This session goes on, and all others are over.
    assert server.post("/api/samples/coins").status_code == 201
    assert accounts.user_of(elsewhere) is None
    assert sign_in(server, "Sara", "secret 11").status_code == 403
    assert sign_in(server, "Sara", "secret 22").status_code == 200
    kinds = [entry["kind"] for entry in fresh.page(1, 10, search="sara")["entries"]]
    assert kinds == [
        "login", "failed", "sample", "password_changed", "failed", "login", "user_added",
    ]  # fmt: skip


def test_the_current_password_cannot_be_guessed(server):
    profile(server, "Sara")
    for _ in range(Attempts.PER_USER):
        assert set_password(server, "wrong", "secret 22").status_code == 422
    assert set_password(server, "secret 11", "secret 22").status_code == 429
    delete = server.post("/api/account/delete", json={"password": "secret 11"})
    assert delete.status_code == 429


def test_delete_the_own_account(server, accounts, fresh, tmp_path):
    me = profile(server, "Sara")
    token = server.cookies["session"]
    assert server.post("/api/account/delete", json={"password": "wrong"}).status_code == 422
    assert server.get("/api/session").json()["user"] == me
    hashed = accounts.user_of(token).password.encode()
    assert hashed in (tmp_path / "accounts.db").read_bytes()

    answer = server.post("/api/account/delete", json={"password": "secret 11"})
    assert answer.status_code == 204 and 'session=""' in answer.headers["set-cookie"]
    assert accounts.user_of(token) is None
    assert sign_in(server, "Sara", "secret 11").status_code == 403
    content = (tmp_path / "accounts.db").read_bytes()
    assert b"sara@lgu.edu.pk" not in content and hashed not in content
    assert ("account_deleted", "Sara <sara@lgu.edu.pk>") in [
        (entry["kind"], entry["person"]) for entry in fresh.page(1, 10)["entries"]
    ]
    # The same person can come back, as somebody new.
    sign_in(server)
    assert add(server, "Sara").json()["id"] > me["id"]


def test_the_last_administrator_stays(server):
    sign_in(server)
    goodbye = {"password": PASSWORD}
    refused = server.post("/api/account/delete", json=goodbye)
    assert refused.status_code == 422 and "only administrator" in refused.json()["detail"]
    add(server, "student")
    assert server.post("/api/account/delete", json=goodbye).status_code == 422
    add(server, "teacher", admin=True)
    assert server.post("/api/account/delete", json=goodbye).status_code == 204
    assert sign_in(server).status_code == 403
    assert sign_in(server, "teacher", "secret 11").json()["admin"] is True


def test_one_person_cannot_use_up_the_saves(server):
    profile(server, "Sara")
    assert server.patch("/api/account", json={"name": "Sara"}).status_code == 200
    assert server.patch("/api/account", json={"name": "?"}).status_code == 422
    for number in range(10):
        assert server.patch("/api/account", json={"name": f"Sara {number}"}).status_code == 200
    assert server.patch("/api/account", json={"name": "Sara"}).status_code == 429
    assert set_password(server, "secret 11", "secret 22").status_code == 429


def test_the_own_account_needs_a_sign_in(client, server, monkeypatch):
    requests = (
        ("PATCH", "/api/account", {"name": "Sara"}),
        ("POST", "/api/account/password", {"current": "a", "password": "b"}),
        ("POST", "/api/account/delete", {"password": "a"}),
    )
    for method, path, details in requests:
        assert server.request(method, path, json=details).status_code == 401
    monkeypatch.setattr(main, "accounts", None)
    for method, path, details in requests:
        assert client.request(method, path, json=details).status_code == 404


# Keeping the file online


class FakeBlobStore:
    """Answers like Vercel Blob, as far as this application uses it."""

    def __init__(self):
        self.data = None
        self.version = 0
        self.calls = []
        self.broken = False
        self.before_upload = None

    def refuse(self, request, code, message):
        body = io.BytesIO(json.dumps({"error": {"message": message}}).encode())
        raise urllib.error.HTTPError(request.full_url, code, message, Message(), body)

    def open(self, request, timeout):
        self.calls.append(request.get_method())
        assert request.get_header("Authorization") == "Bearer vercel_blob_rw_StOrE1_secret"
        if self.broken:
            raise urllib.error.URLError("no connection")
        answer = io.BytesIO()
        answer.headers = Message()
        if request.get_method() == "GET":
            assert request.full_url == (
                "https://store1.private.blob.vercel-storage.com/accounts.db?cache=0"
            )
            if self.data is None:
                self.refuse(request, 404, "not found")
            answer.write(self.data)
        else:
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(request.full_url).query)
            assert query == {"pathname": ["accounts.db"]}
            assert request.get_header("X-vercel-blob-access") == "private"
            if self.before_upload:
                self.before_upload, action = None, self.before_upload
                action()
            expected = request.get_header("X-if-match")
            if self.data is not None and expected is None:
                self.refuse(request, 400, "This blob already exists")
            if expected is not None and expected != f'"{self.version}"':
                self.refuse(request, 412, "Precondition failed")
            self.data = request.data
            self.version += 1
            answer.write(json.dumps({"etag": f'"{self.version}"'}).encode())
        answer.headers["ETag"] = f'"{self.version}"'
        answer.seek(0)
        return answer


@pytest.fixture
def blob_store(monkeypatch):
    fake = FakeBlobStore()
    monkeypatch.setenv("BLOB_READ_WRITE_TOKEN", "vercel_blob_rw_StOrE1_secret")
    monkeypatch.setattr(database.urllib.request, "urlopen", fake.open)
    return fake


def server_copy() -> Accounts:
    return Accounts(OnlineDatabase(BlobFile("accounts.db")), PASSWORD)


def test_online_accounts_are_shared_by_all_server_copies(blob_store):
    one, two = server_copy(), server_copy()
    admin = one.sign_in("admin", PASSWORD)
    assert two.sign_in("admin", PASSWORD) == admin
    assert two.user_of(one.new_token(admin)) == admin
    assert blob_store.data.startswith(b"SQLite format 3")

    # The second copy looks again when it does not know somebody.
    two._database._checked -= accounts_module.RECENT_AGE + 1
    student = one.add(admin, "student", "student@lgu.edu.pk", "secret 11", False)
    assert two.sign_in("student@lgu.edu.pk", "secret 11") == student


def test_the_accounts_are_ready_before_signing_in(blob_store, client, monkeypatch):
    monkeypatch.setattr(main, "accounts", server_copy())
    assert client.get("/api/session").json() == SIGNED_OUT
    assert blob_store.data.startswith(b"SQLite format 3")
    before = len(blob_store.calls)
    assert client.get("/api/session").status_code == 200
    assert sign_in(client).status_code == 200
    assert len(blob_store.calls) == before


def test_online_accounts_are_not_read_for_every_request(blob_store):
    accounts = server_copy()
    token = accounts.new_token(accounts.sign_in("admin", PASSWORD))
    before = len(blob_store.calls)
    for _ in range(20):
        assert accounts.user_of(token)
        assert accounts.user_of(f"1.{'0' * 24}.1.9999999999.00.00") is None
    assert len(blob_store.calls) == before


def test_an_attack_cannot_use_up_the_reads_of_a_month(blob_store, monkeypatch):
    now = [accounts_module.time.monotonic()]
    started = accounts_module.time.time() - now[0]
    monkeypatch.setattr(accounts_module.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(accounts_module.time, "time", lambda: started + now[0])
    monkeypatch.setattr(passwords, "matches", lambda password, stored: password == stored)
    monkeypatch.setattr(passwords, "make_hash", lambda password: password)
    accounts = server_copy()
    admin = accounts.sign_in("admin", PASSWORD)
    old = accounts.new_token(admin)
    accounts.update(admin, admin.id, password="secret 22")
    before, day = len(blob_store.calls), 24 * 60 * 60
    for _ in range(day // 30):
        now[0] += 30
        assert accounts.sign_in("nobody@lgu.edu.pk", "wrong") is None
        assert accounts.sign_in("admin", PASSWORD) is None
        assert accounts.user_of(old) is None
    assert set(blob_store.calls[before:]) == {"GET"}
    assert (len(blob_store.calls) - before) * 30 < 10_000


def test_a_store_that_does_not_answer_is_not_asked_all_the_time(blob_store):
    accounts = server_copy()
    token = accounts.new_token(accounts.sign_in("admin", PASSWORD))
    accounts._database._checked = float("-inf")
    blob_store.broken = True
    before = len(blob_store.calls)
    for _ in range(10):
        assert accounts.user_of(token)
    assert len(blob_store.calls) == before + 1


def test_a_new_password_is_known_to_all_copies_at_once(blob_store):
    one, two = server_copy(), server_copy()
    admin = one.sign_in("admin", PASSWORD)
    assert two.user_of(one.new_token(admin))
    changed = one.update(admin, admin.id, password="secret 22")
    assert two.user_of(one.new_token(changed)) == changed


def test_a_new_name_is_known_to_all_copies_at_once(blob_store):
    one, two = server_copy(), server_copy()
    admin = one.sign_in("admin", PASSWORD)
    sara = one.add(admin, "Sara", "sara@lgu.edu.pk", "secret 11", False)
    before = one.new_token(sara)
    assert two.user_of(before) == sara
    changed = one.change_own(sara, name="Sara Khan")
    token = one.new_token(changed)
    calls = len(blob_store.calls)
    for _ in range(5):
        assert two.user_of(token).name == "Sara Khan"
    assert len(blob_store.calls) == calls + 1
    # Sessions on other devices go on.
    assert two.user_of(before).name == "Sara Khan" and one.user_of(before)


def test_an_older_copy_does_not_undo_a_new_password(blob_store):
    one, two = server_copy(), server_copy()
    admin = one.sign_in("admin", PASSWORD)
    two.sign_in("admin", PASSWORD)
    one.update(admin, admin.id, password="secret 22")
    # The second copy has compared the old password, and does not know the new one yet.
    for change in (lambda: two.change_own(admin, name="Boss"), lambda: two.close(admin)):
        with pytest.raises(AccountError, match="a moment ago"):
            change()


def test_changes_at_the_same_time_are_all_kept(blob_store):
    one, two = server_copy(), server_copy()
    admin = one.sign_in("admin", PASSWORD)
    two.sign_in("admin", PASSWORD)
    blob_store.before_upload = lambda: two.add(admin, "second", "s2@lgu.edu.pk", "secret 11", False)
    one.add(admin, "first", "s1@lgu.edu.pk", "secret 11", False)
    assert [user.name for user in one.all(admin)] == ["admin", "first", "second"]


def test_two_copies_set_up_at_the_same_time(blob_store):
    one, two = server_copy(), server_copy()
    blob_store.before_upload = lambda: two.sign_in("admin", PASSWORD)
    admin = one.sign_in("admin", PASSWORD)
    assert two.user_of(one.new_token(admin)) == admin


def test_when_the_store_does_not_answer(blob_store, client, monkeypatch):
    accounts = server_copy()
    monkeypatch.setattr(main, "accounts", accounts)
    blob_store.broken = True
    answer = sign_in(client)
    assert answer.status_code == 503
    assert answer.json()["detail"].startswith("The accounts cannot be reached")
    assert client.post("/api/samples/coins").status_code == 401
    client.cookies.set("session", "1.9999999999.00.00")
    assert client.post("/api/samples/coins").status_code == 503

    blob_store.broken = False
    assert sign_in(client).status_code == 200
    # Whoever is signed in can go on with their images, but nothing can be changed.
    blob_store.broken = True
    accounts._database._checked = float("-inf")
    assert client.post("/api/samples/coins").status_code == 201
    assert add(client, "student").status_code == 503
    blob_store.broken = False
    assert [user["name"] for user in client.get("/api/users").json()] == ["admin"]


def test_errors_change_nothing_online(blob_store):
    accounts = server_copy()
    admin = accounts.sign_in("admin", PASSWORD)
    version = blob_store.version
    with pytest.raises(AccountError):
        accounts.update(admin, admin.id, admin=False)
    assert blob_store.version == version


def test_without_a_store_nobody_gets_in(monkeypatch):
    monkeypatch.delenv("BLOB_READ_WRITE_TOKEN", raising=False)
    monkeypatch.delenv("BLOB_STORE_ID", raising=False)
    with pytest.raises(Unavailable):
        server_copy().sign_in("admin", PASSWORD)


def test_the_token_of_a_request_can_be_used(monkeypatch):
    monkeypatch.delenv("BLOB_READ_WRITE_TOKEN", raising=False)
    monkeypatch.setenv("BLOB_STORE_ID", "store_AbC")
    reset = database.request_token.set("short-lived")
    address, token, extra = BlobFile("accounts.db")._access()
    database.request_token.reset(reset)
    assert address == "https://abc.private.blob.vercel-storage.com/accounts.db"
    assert token == "short-lived" and extra == {"x-vercel-blob-store-id": "AbC"}


def test_accounts_depend_on_the_environment(monkeypatch, tmp_path):
    monkeypatch.setattr(accounts_module, "LOCAL_FILE", tmp_path / "accounts.db")
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    monkeypatch.delenv("VERCEL", raising=False)
    assert accounts_module.from_environment() is None
    monkeypatch.setenv("ADMIN_PASSWORD", PASSWORD)
    accounts_module.from_environment().sign_in("admin", PASSWORD)
    # Once there are accounts, the variable is no longer needed.
    monkeypatch.delenv("ADMIN_PASSWORD")
    assert accounts_module.from_environment().sign_in("admin", PASSWORD)
    # Online there is no way around the accounts.
    monkeypatch.setenv("VERCEL", "1")
    assert accounts_module.from_environment() is not None
