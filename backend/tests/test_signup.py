"""Signing up, and choosing a new password, with codes that are sent by email."""

import base64
import hashlib
import itertools
import json
import re
import smtplib
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from app import accounts as accounts_module
from app import codes as codes_module
from app import mail, main, passwords, robots
from app.accounts import AccountError, Accounts, roll_number
from app.codes import TRIES, Codes
from app.database import LocalDatabase

from .test_accounts import (  # noqa: F401
    PASSWORD, accounts, add, blob_store, clock, fresh, server, server_copy, sign_in,
)  # fmt: skip

ROLL, EMAIL = "Fa-23/BSCS/001", "student1@lgu.edu.pk"


class Mailbox:
    """Keeps the emails instead of sending them."""

    def __init__(self):
        self.emails = []

    def send(self, to, subject, text):
        self.emails.append((to, subject, text))

    @property
    def code(self) -> str:
        return re.search(r"^ +(\d{6})$", self.emails[-1][2], re.M)[1]


@pytest.fixture
def mailbox(monkeypatch) -> Mailbox:
    box = Mailbox()
    monkeypatch.setattr(main, "codes", Codes())
    monkeypatch.setattr(robots, "BITS", 3)
    monkeypatch.setattr(mail, "is_set_up", lambda: True)
    monkeypatch.setattr(mail, "send", box.send)
    return box


def solve(client) -> dict:
    """What the browser does after a click on "I'm not a robot"."""
    asked = client.get("/api/puzzle").json()
    puzzle, answers = asked.get("puzzle", ""), []
    for number in range(asked.get("count", 0)):
        for answer in itertools.count():
            digest = hashlib.sha256(f"{puzzle}.{number}.{answer}".encode()).digest()
            if not int.from_bytes(digest) >> (256 - asked["bits"]):
                answers.append(answer)
                break
    return {"puzzle": puzzle, "answers": answers}


def sign_up(client, username=ROLL, email=EMAIL):
    details = {"username": username, "email": email, "proof": solve(client)}
    return client.post("/api/signup", json=details)


def forget(client, name):
    return client.post("/api/reset", json={"username": name, "proof": solve(client)})


def confirm(client, path, ticket, code, password="secret 11"):
    details = {"ticket": ticket, "code": code, "password": password}
    return client.post(f"/api/{path}/confirm", json=details)


def join(client, mailbox, **details):
    ticket = sign_up(client, **details).json()["ticket"]
    return confirm(client, "signup", ticket, mailbox.code)


def wrong(code: str) -> str:
    return f"{(int(code) + 1) % 1_000_000:06}"


# Signing up


def test_sign_up(server, mailbox):
    asked = sign_up(server, " fa23 bscs 1 ", " Student1@LGU.edu.pk ")
    assert asked.status_code == 202 and asked.json()["username"] == ROLL
    assert [to for to, _, _ in mailbox.emails] == [EMAIL]
    assert mailbox.code not in asked.text
    assert sign_in(server, ROLL, "secret 11").status_code == 403

    ticket = asked.json()["ticket"]
    refused = confirm(server, "signup", ticket, wrong(mailbox.code))
    assert refused.status_code == 422
    assert "not correct" in refused.json()["detail"]
    assert server.post("/api/samples/coins").status_code == 401

    joined = confirm(server, "signup", ticket, f" {mailbox.code[:3]} {mailbox.code[3:]} ")
    assert joined.status_code == 201
    user = joined.json()
    assert (user["username"], user["email"], user["admin"]) == (ROLL, EMAIL, False)
    assert server.post("/api/samples/coins").status_code == 201
    assert server.get("/api/users").status_code == 403


@pytest.mark.parametrize("name", [ROLL, "fa-2023/bscs/1", "FA23-BSCS-001", " STUDENT1@lgu.edu.pk"])
def test_log_in_with_roll_number_or_email(server, mailbox, name):
    join(server, mailbox)
    assert sign_in(server, name, "secret 11").json()["username"] == ROLL
    assert sign_in(server, name, "secret 22").status_code == 403


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Fa-23/BSCS/085", "Fa-23/BSCS/085"),
        ("sp-2024-bsse-7", "Sp-24/BSSE/007"),
        ("FA20BSCS1234", "Fa-20/BSCS/1234"),
        ("Fa-23/BS-DS/085", "Fa-23/BS-DS/085"),
        ("fa_23_bscs_085", "Fa-23/BSCS/085"),
        ("admin", None),
        ("Fa-23/085", None),
        ("Fa-23/BSCS/", None),
        ("Fa-23/BSCS/085 x", None),
    ],
)
def test_roll_numbers(text, expected):
    assert roll_number(text) == expected


@pytest.mark.parametrize(
    "email",
    [
        "", "student", "student@gmail.com", "student@lgu.edu.pk.example.com",
        "student@notlgu.edu.pk", "student+2@lgu.edu.pk", "a b@lgu.edu.pk",
        "x@gmail.com,student@lgu.edu.pk", "student@lgu.edu.pk\nBcc: x@gmail.com",
    ],
)  # fmt: skip
def test_only_university_addresses(server, mailbox, email):
    refused = sign_up(server, email=email)
    assert refused.status_code == 422
    assert "ends in lgu.edu.pk" in refused.json()["detail"]
    assert mailbox.emails == []


def test_addresses_of_departments_are_fine(server, mailbox):
    assert sign_up(server, email="student@cs.lgu.edu.pk").status_code == 202


def test_mistakes_are_found_before_the_email(server, mailbox):
    assert "Fa-23/BSCS/085" in sign_up(server, username="student").json()["detail"]
    assert mailbox.emails == []


def test_short_passwords_do_not_use_up_the_tries(server, mailbox):
    ticket = sign_up(server).json()["ticket"]
    for _ in range(TRIES + 1):
        refused = confirm(server, "signup", ticket, mailbox.code, "12345678")
        assert refused.status_code == 422 and "password" in refused.json()["detail"]
    assert confirm(server, "signup", ticket, mailbox.code).status_code == 201


@pytest.mark.parametrize(
    "details, name",
    [
        ({"email": "other@lgu.edu.pk"}, "This roll number"),
        ({"username": "Fa-23/BSCS/002"}, "You already have"),
        ({"username": "FA2023-bscs-1", "email": "other@lgu.edu.pk"}, "This roll number"),
        ({"username": "Fa-23/BSCS/085", "email": "other@lgu.edu.pk"}, "This roll number"),
    ],
)
def test_only_the_email_tells_about_an_account(server, mailbox, details, name):
    sign_in(server)
    add(server, "fa23-bscs-085")
    join(server, mailbox)
    asked = sign_up(server, **details)
    # The same answer as for everybody else, but there is no code in the email.
    assert asked.status_code == 202 and set(asked.json()) == {"ticket", "username"}
    to, subject, text = mailbox.emails[-1]
    assert to == details.get("email", EMAIL) and subject.startswith(name)
    assert not re.search(r"\b\d{6}\b", subject + text)
    # Only the owner learns more about the account.
    assert (EMAIL in text) is False and ("Its username is" in text) is (to == EMAIL)


def test_two_people_with_the_same_roll_number(server, mailbox):
    first = sign_up(server).json()["ticket"]
    first_code = mailbox.code
    second = sign_up(server, email="other@lgu.edu.pk").json()["ticket"]
    assert confirm(server, "signup", second, mailbox.code).status_code == 201
    assert confirm(server, "signup", first, first_code).status_code == 409


def test_a_code_works_again_when_the_password_was_refused(server, mailbox):
    ticket = sign_up(server).json()["ticket"]
    refused = confirm(server, "signup", ticket, mailbox.code, "fa23bscs001")
    assert refused.status_code == 422 and "username" in refused.json()["detail"]
    assert confirm(server, "signup", ticket, mailbox.code).status_code == 201
    server.cookies.clear()
    assert "used already" in confirm(server, "signup", ticket, mailbox.code).json()["detail"]


# The check "I'm not a robot"


def test_emails_need_a_solved_puzzle(server, mailbox):
    person = {"username": ROLL, "email": EMAIL}
    solved = solve(server)
    wrong_answers = [
        {},
        {"puzzle": "", "answers": []},
        {**solved, "answers": solved["answers"][:-1]},
        {**solved, "answers": [answer + 1 for answer in solved["answers"]]},
        {**solved, "puzzle": "9" + solved["puzzle"]},
        {**solved, "puzzle": "é.ü.\ud800"},
        {**solved, "answers": [2**60] * 16},
    ]
    for proof in wrong_answers:
        for path in "signup", "reset":
            content = json.dumps({**person, "proof": proof})
            assert server.post(f"/api/{path}", content=content).status_code == 422
    assert mailbox.emails == []
    assert server.post("/api/signup", json={**person, "proof": solved}).status_code == 202
    again = server.post("/api/reset", json={**person, "proof": solved})
    assert again.status_code == 422 and "robot" in again.json()["detail"]


def test_solved_puzzles_expire(server, mailbox, clock):  # noqa: F811
    proof = solve(server)
    clock(robots.LIFETIME + 1)
    details = {"username": ROLL, "email": EMAIL, "proof": proof}
    assert server.post("/api/signup", json=details).status_code == 422


# Codes


def test_codes_cannot_be_guessed(server, mailbox):
    ticket = sign_up(server).json()["ticket"]
    for _ in range(TRIES):
        assert confirm(server, "signup", ticket, wrong(mailbox.code)).status_code == 422
    assert confirm(server, "signup", ticket, mailbox.code).status_code == 429
    assert join(server, mailbox).status_code == 201


def test_codes_expire(server, mailbox, monkeypatch):
    ticket = sign_up(server).json()["ticket"]
    now = codes_module.time.time()
    monkeypatch.setattr(codes_module.time, "time", lambda: now + codes_module.LIFETIME + 1)
    assert "expired" in confirm(server, "signup", ticket, mailbox.code).json()["detail"]


def test_changed_tickets_are_refused(server, mailbox):
    content, _, signature = sign_up(server).json()["ticket"].partition(".")
    other, _, _ = sign_up(server, "Fa-23/BSCS/002", "x@lgu.edu.pk").json()["ticket"].partition(".")
    first_code = re.search(r"\d{6}", mailbox.emails[0][1])[0]
    deep = base64.urlsafe_b64encode(b"[" * 1400).decode()
    made_up = "", ".", "abc", "é.ü", "W10=.00", "e30=.00", f"{other}.{signature}", f"{deep}.0.0"
    for ticket in made_up:
        assert confirm(server, "signup", ticket, first_code).status_code == 422
    # Neither letters outside of ASCII nor broken ones confuse the server.
    for ticket, code in (f"{content}.é", first_code), (f"{content}.{signature}", "\ud800"):
        body = json.dumps({"ticket": ticket, "code": code, "password": "secret 11"})
        assert server.post("/api/signup/confirm", content=body).status_code == 422
    # A code is good for one purpose only.
    assert confirm(server, "reset", f"{content}.{signature}", first_code).status_code == 422
    assert confirm(server, "signup", f"{content}.{signature}", "é").status_code == 422
    assert confirm(server, "signup", f"{content}.{signature}", first_code).status_code == 201


def test_nobody_can_fill_a_mailbox(server, mailbox):
    for _ in range(3):
        assert sign_up(server).status_code == 202
    assert sign_up(server).status_code == 429
    assert len(mailbox.emails) == 3
    assert sign_up(server, "Fa-23/BSCS/002", "other@lgu.edu.pk").status_code == 202


# Forgotten passwords


@pytest.mark.parametrize("name", [ROLL, "fa23bscs1", EMAIL])
def test_a_new_password_by_email(server, accounts, mailbox, name):
    join(server, mailbox)
    old = server.cookies["session"]
    server.cookies.clear()
    asked = forget(server, name)
    assert asked.status_code == 202 and mailbox.emails[-1][0] == EMAIL
    assert EMAIL not in asked.text
    ticket, code = asked.json()["ticket"], mailbox.code
    assert confirm(server, "reset", ticket, wrong(code), "secret 22").status_code == 422
    assert confirm(server, "reset", ticket, code, "short").status_code == 422
    assert confirm(server, "reset", ticket, code, "secret 22").json()["username"] == ROLL
    assert server.post("/api/samples/coins").status_code == 201

    assert accounts.user_of(old) is None
    assert sign_in(server, ROLL, "secret 11").status_code == 403
    assert sign_in(server, ROLL, "secret 22").status_code == 200
    again = confirm(server, "reset", ticket, code, "secret 33")
    assert again.status_code == 422 and "used already" in again.json()["detail"]


def test_nobody_learns_who_has_an_account(server, mailbox, fresh):  # noqa: F811
    join(server, mailbox)
    sign_in(server)
    add(server, "teacher")
    server.cookies.clear()
    names = ROLL, "teacher", "nobody", "Fa-23/BSCS/999", "x@lgu.edu.pk", "", "\u0000"
    answers = [[forget(server, name) for _ in range(4)] for name in names]
    for tries in answers:
        assert [answer.status_code for answer in tries] == [202, 202, 202, 429]
        assert set(tries[0].json()) == {"ticket"}
        assert tries[3].json() == answers[0][3].json()
    # Three emails in a quarter of an hour, and one of them was the code for signing up.
    assert [to for to, *_ in mailbox.emails] == [EMAIL] * 3
    refused = confirm(server, "reset", answers[2][0].json()["ticket"], "123456")
    assert "not correct" in refused.json()["detail"]
    # Administrators can see why somebody did not get an email.
    notes = [entry["detail"] for entry in fresh.page(1, 100, "signups")["entries"]]
    assert "The account has no email address" in notes and "There is no such account" in notes


# Sending


def test_without_a_mail_account(server, monkeypatch):
    monkeypatch.setattr(robots, "BITS", 3)
    monkeypatch.delenv("MAIL_ADDRESS", raising=False)
    monkeypatch.setenv("MAIL_APP_PASSWORD", "abcd")
    assert server.get("/api/session").json()["emails"] is False
    assert sign_up(server).status_code == 503


def test_without_accounts_nobody_signs_up(client, mailbox, monkeypatch):
    monkeypatch.setattr(main, "accounts", None)
    assert sign_up(client).status_code == 404
    assert forget(client, ROLL).status_code == 404


class FakeGmail:
    sent, error = [], None

    def __init__(self, server, port, timeout, context):
        assert (server, port) == ("smtp.gmail.com", 465) and context.check_hostname

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def login(self, address, password):
        assert (address, password) == ("project@example.com", "abcdefgh")

    def send_message(self, message):
        if self.error:
            raise self.error
        self.sent.append(message)


def test_the_email(server, monkeypatch, caplog):
    monkeypatch.setenv("MAIL_ADDRESS", " project@example.com ")
    monkeypatch.setenv("MAIL_APP_PASSWORD", "abcd efgh")
    monkeypatch.setattr(main, "codes", Codes())
    monkeypatch.setattr(robots, "BITS", 3)
    monkeypatch.setattr(mail.smtplib, "SMTP_SSL", FakeGmail)
    monkeypatch.setattr(FakeGmail, "sent", [])
    assert server.get("/api/session").json()["emails"] is True
    ticket = sign_up(server).json()["ticket"]
    [message] = FakeGmail.sent
    assert message["To"] == EMAIL and "project@example.com" in message["From"]
    code = re.fullmatch(r"(\d{6}) is your code", message["Subject"])[1]
    assert f"\n    {code}\n" in message.get_content()
    assert confirm(server, "signup", ticket, code).status_code == 201

    monkeypatch.setattr(FakeGmail, "error", smtplib.SMTPRecipientsRefused({"b@lgu.edu.pk": (5, b"")}))
    failed = sign_up(server, "Fa-23/BSCS/002", "b@lgu.edu.pk")
    assert failed.status_code == 503 and "could not be sent" in failed.json()["detail"]
    assert "SMTPRecipientsRefused" in caplog.text and "b@lgu" not in caplog.text


# The file with the accounts

OLD_TABLES = """
CREATE TABLE users (
    id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL, lookup TEXT NOT NULL UNIQUE,
    password TEXT NOT NULL, admin INTEGER NOT NULL, created TEXT NOT NULL
);
CREATE TABLE settings (name TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


def test_files_of_the_last_version_can_still_be_used(tmp_path):
    path = tmp_path / "accounts.db"
    connection = sqlite3.connect(path)
    connection.executescript(OLD_TABLES)
    insert = (
        "INSERT INTO users (username, lookup, password, admin, created) VALUES (?, ?, ?, ?, ?)"
    )
    for name, admin in ("admin", 1), ("teacher", 0):
        hashed = passwords.make_hash(f"{name} secret")
        connection.execute(insert, [name, name, hashed, admin, "2026-12-25T00:00:00Z"])
    first = passwords.make_hash(PASSWORD)
    connection.execute("INSERT INTO settings VALUES ('key', ?)", ["ab" * 32])
    connection.execute("INSERT INTO settings VALUES ('first_password', ?)", [first])
    connection.commit()

    accounts = Accounts(LocalDatabase(path), PASSWORD)
    assert accounts.key() == "ab" * 32
    admin = accounts.sign_in("admin", "admin secret")
    assert admin.admin and accounts.sign_in("admin", PASSWORD) is None
    assert accounts.join(ROLL, EMAIL, "secret 11").email == EMAIL
    # The last version can go on with the file as well.
    connection.execute(insert, ["late", "late", first, 0, "2026-12-25T00:00:00Z"])
    connection.commit()
    names = [(user.username, user.email) for user in accounts.all(admin)]
    assert names == [("admin", None), (ROLL, EMAIL), ("late", None), ("teacher", None)]


def test_the_saves_of_a_month_are_enough(tmp_path, monkeypatch):
    now = [accounts_module.time.time()]
    monkeypatch.setattr(accounts_module.time, "time", lambda: now[0])
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.execute("CREATE TABLE settings (name TEXT PRIMARY KEY, value TEXT NOT NULL)")
    saves = 0
    for _ in range(30 * 24):
        now[0] += 60 * 60
        for _ in range(100):
            try:
                accounts_module._count_save(connection)
                saves += 1
            except AccountError:
                break
    # The activity log has its own 400, and the free plan allows 2,000.
    assert 1300 < saves <= 1400


def test_strangers_cannot_cause_saves(blob_store, client, mailbox, monkeypatch):  # noqa: F811
    people = server_copy()
    monkeypatch.setattr(main, "accounts", people)
    people.sign_in("admin", PASSWORD)
    version, calls = blob_store.version, len(blob_store.calls)
    ticket = sign_up(client).json()["ticket"]
    confirm(client, "signup", ticket, wrong(mailbox.code))
    sign_up(client, "Fa-23/BSCS/002", "other@lgu.edu.pk")
    assert blob_store.version == version and len(blob_store.calls) == calls
    assert confirm(client, "signup", ticket, mailbox.code).status_code == 422
    assert confirm(client, "signup", ticket, re.search(r"\d{6}", mailbox.emails[0][1])[0]).is_success
    assert blob_store.version == version + 1


def test_a_whole_class_signs_up_at_once(blob_store, monkeypatch):  # noqa: F811
    copies = [server_copy() for _ in range(3)]
    copies[0].sign_in("admin", PASSWORD)
    for people in copies:
        people.prepare()
    one_at_a_time, original = threading.Lock(), blob_store.open

    def answer(request, timeout):
        with one_at_a_time:
            return original(request, timeout)

    monkeypatch.setattr("app.database.urllib.request.urlopen", answer)

    def student(number):
        people = copies[number % 3]
        user = people.join(f"Fa-23/BSCS/{number:03}", f"s{number}@lgu.edu.pk", "secret 11")
        token = people.new_token(user)
        return [other.user_of(token) == user for other in copies]

    with ThreadPoolExecutor(15) as pool:
        assert all(all(found) for found in pool.map(student, range(45)))
    admin = copies[1].sign_in("admin", PASSWORD)
    assert len(copies[1].all(admin)) == 46


def test_previews_have_their_own_accounts(monkeypatch):
    names = []
    monkeypatch.setattr(accounts_module, "BlobFile", names.append)
    monkeypatch.setattr(accounts_module, "OnlineDatabase", lambda file: None)
    monkeypatch.setenv("VERCEL", "1")
    for environment in "production", "preview", "":
        monkeypatch.setenv("VERCEL_ENV", environment)
        accounts_module.from_environment()
    assert names == ["accounts.db", "accounts-preview.db", "accounts.db"]
