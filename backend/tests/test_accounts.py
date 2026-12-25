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
    "accounts": True, "emails": False, "user": None, "idle_minutes": 60, "seconds_left": None,
}  # fmt: skip


@pytest.fixture(autouse=True)
def fresh(monkeypatch, tmp_path):
    """Nobody has tried anything yet, and nothing was written down."""
    monkeypatch.setattr(main, "attempts", Attempts())
    monkeypatch.setattr(main, "blocked", Limit("login-blocked", 1, Attempts.WINDOW))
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


def sign_in(client, username="admin", password=PASSWORD):
    client.cookies.clear()
    return client.post("/api/session", json={"username": username, "password": password})


def add(client, username, password="secret 11", admin=False):
    return client.post(
        "/api/users", json={"username": username, "password": password, "admin": admin}
    )


# Signing in


def test_without_accounts_everything_is_open(client, monkeypatch):
    monkeypatch.setattr(main, "accounts", None)
    assert client.get("/api/session").json() == {"accounts": False, "emails": False, "user": None}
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
    assert wrong.json()["detail"] == "The roll number, email, or password is not correct."
    assert sign_in(server, "nobody").json() == wrong.json()
    assert server.post("/api/samples/coins").status_code == 401

    right = sign_in(server, " Admin ")
    assert right.status_code == 200
    assert right.json()["username"] == "admin" and right.json()["admin"] is True
    assert "password" not in right.json()
    assert "HttpOnly" in right.headers["set-cookie"]
    assert server.get("/api/session").json()["user"]["username"] == "admin"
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
    student = accounts.add(admin, "student", "secret 11", False)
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
        assert server.get("/api/session").json()["user"]["username"] == "admin"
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
    assert rescued.admin
    assert later.sign_in("admin", "another one") is None
    other = later.add(rescued, "other", "secret 11", True)
    later.remove(other, rescued.id)
    assert later.sign_in("admin", "rescue me") is None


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
    added = add(server, " Fa-23/BSCS/085 ")
    assert added.status_code == 201
    assert added.json()["username"] == "Fa-23/BSCS/085" and added.json()["admin"] is False
    assert add(server, "instructor", admin=True).json()["admin"] is True
    names = [user["username"] for user in server.get("/api/users").json()]
    assert names == ["admin", "instructor", "Fa-23/BSCS/085"]

    again = add(server, "fa-23/bscs/085")
    assert again.status_code == 409
    assert again.json()["detail"] == "There is already a user named fa-23/bscs/085."

    assert sign_in(server, "FA-23/bscs/085", "secret 11").status_code == 200
    assert server.post("/api/samples/coins").status_code == 201


@pytest.mark.parametrize("username", ["", "a", "x" * 41, "<b>", "-dash", "line\nbreak!"])
def test_usernames_are_checked(server, username):
    sign_in(server)
    assert add(server, username).status_code == 422


@pytest.mark.parametrize("password", ["", "1234567", "x" * 201, "student1", "Password123", "ababababab"])
def test_passwords_are_checked(server, password):
    sign_in(server)
    answer = add(server, "student", password)
    assert answer.status_code == 422
    assert isinstance(answer.json()["detail"], str)


@pytest.mark.parametrize("password", ["Fa-23/BSCS/085", "fa23bscs085", "FA23_BSCS_085"])
def test_the_username_is_no_password(server, password):
    sign_in(server)
    assert add(server, "Fa-23/BSCS/085", password).status_code == 422
    student = add(server, "Fa-23/BSCS/085").json()
    changed = server.patch(f"/api/users/{student['id']}", json={"password": password})
    assert changed.status_code == 422 and "username" in changed.json()["detail"]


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
    token = accounts.new_token(accounts.sign_in("student", "secret 11"))
    assert server.patch(f"/api/users/{student['id']}", json={"password": "secret 22"}).is_success
    assert accounts.user_of(token) is None
    assert accounts.sign_in("student", "secret 11") is None
    assert accounts.sign_in("student", "secret 22")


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
    token = accounts.new_token(accounts.sign_in("student", "secret 11"))
    assert server.delete(f"/api/users/{student['id']}").status_code == 204
    assert accounts.user_of(token) is None
    assert accounts.sign_in("student", "secret 11") is None
    assert server.patch(f"/api/users/{student['id']}", json={"admin": True}).status_code == 404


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
    student = one.add(admin, "student", "secret 11", False)
    assert two.sign_in("student", "secret 11") == student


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
        assert accounts.sign_in("nobody", "wrong") is None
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


def test_changes_at_the_same_time_are_all_kept(blob_store):
    one, two = server_copy(), server_copy()
    admin = one.sign_in("admin", PASSWORD)
    two.sign_in("admin", PASSWORD)
    blob_store.before_upload = lambda: two.add(admin, "second", "secret 11", False)
    one.add(admin, "first", "secret 11", False)
    assert [user.username for user in one.all(admin)] == ["admin", "first", "second"]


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
    assert [user["username"] for user in client.get("/api/users").json()] == ["admin"]


def test_errors_change_nothing_online(blob_store):
    accounts = server_copy()
    admin = accounts.sign_in("admin", PASSWORD)
    version = blob_store.version
    with pytest.raises(AccountError):
        accounts.add(admin, "admin", "secret 11", False)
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
