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
from app.accounts import AccountError, Accounts
from app.codes import TRIES, Codes
from app.database import LocalDatabase

from .test_accounts import (  # noqa: F401
    PASSWORD, accounts, add, blob_store, clock, fresh, server, server_copy, sign_in,
)  # fmt: skip

NAME, EMAIL = "Sara Khan", "student1@lgu.edu.pk"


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


def sign_up(client, email=EMAIL, name=NAME):
    details = {"name": name, "email": email, "proof": solve(client)}
    return client.post("/api/signup", json=details)


def forget(client, email=EMAIL):
    return client.post("/api/reset", json={"email": email, "proof": solve(client)})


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
    asked = sign_up(server, " Student1@LGU.edu.pk ", "  Sara   Khan ")
    assert asked.status_code == 202 and set(asked.json()) == {"ticket"}
    assert [to for to, _, _ in mailbox.emails] == [EMAIL]
    assert mailbox.code not in asked.text
    assert sign_in(server, EMAIL, "secret 11").status_code == 403

    ticket = asked.json()["ticket"]
    refused = confirm(server, "signup", ticket, wrong(mailbox.code))
    assert refused.status_code == 422
    assert "not correct" in refused.json()["detail"]
    assert server.post("/api/samples/coins").status_code == 401

    joined = confirm(server, "signup", ticket, f" {mailbox.code[:3]} {mailbox.code[3:]} ")
    assert joined.status_code == 201
    user = joined.json()
    assert (user["name"], user["email"], user["admin"]) == (NAME, EMAIL, False)
    assert server.post("/api/samples/coins").status_code == 201
    assert server.get("/api/users").status_code == 403


def test_log_in_with_the_email_address_only(server, mailbox):
    join(server, mailbox)
    for email in EMAIL, " STUDENT1@lgu.edu.pk":
        assert sign_in(server, email, "secret 11").json()["name"] == NAME
        assert sign_in(server, email, "secret 22").status_code == 403
    details = {"email": NAME, "password": "secret 11"}
    assert server.post("/api/session", json=details).status_code == 403


def test_several_people_can_have_the_same_name(server, mailbox):
    first = join(server, mailbox).json()
    second = join(server, mailbox, email="student2@lgu.edu.pk").json()
    assert first["name"] == second["name"] and first["id"] != second["id"]
    assert sign_in(server, EMAIL, "secret 11").json()["id"] == first["id"]


@pytest.mark.parametrize(
    "email",
    [
        "", "student", "student@gmail", "student@localhost", "student@1.2.3.4", "a b@gmail.com",
        "a..b@gmail.com", ".a@gmail.com", "a@-gmail.com", "a@b@gmail.com", "<x@gmail.com>",
        "x@gmail.com,student@lgu.edu.pk", "student@lgu.edu.pk\nBcc: x@gmail.com",
        "x@gm\u0430il.com", "x" * 65 + "@gmail.com",
    ],
)  # fmt: skip
def test_only_complete_addresses(server, mailbox, email):
    refused = sign_up(server, email=email)
    assert refused.status_code == 422
    assert "complete email address" in str(refused.json()["detail"])
    assert mailbox.emails == []


@pytest.mark.parametrize(
    "email",
    [
        "sara.khan@gmail.com", "sara_1@yahoo.co.uk", "o'neil@mail.uni-example.de",
        "123@qq.com", "x@xn--bcher-kva.example", "student@cs.lgu.edu.pk",
    ],
)  # fmt: skip
def test_everybody_can_sign_up(server, mailbox, email):
    user = join(server, mailbox, email=email.upper()).json()
    assert mailbox.emails[0][0] == email
    assert (user["email"], user["admin"]) == (email, False)
    server.cookies.clear()
    assert sign_in(server, email, "secret 11").status_code == 200

    server.cookies.clear()
    ticket = forget(server, email).json()["ticket"]
    assert confirm(server, "reset", ticket, mailbox.code, "secret 22").status_code == 200


def test_one_person_cannot_use_endless_spellings_of_an_address(server, mailbox):
    for email in "sara+1@gmail.com", "student1+x@lgu.edu.pk":
        for refused in sign_up(server, email=email), forget(server, email):
            assert refused.status_code == 422 and "Leave out the “+”" in refused.json()["detail"]
    assert mailbox.emails == []


def test_mistakes_are_found_before_the_email(server, mailbox):
    for name in "", "x", "Sara <sara@lgu.edu.pk>":
        assert "A name has 2 to 60" in sign_up(server, name=name).json()["detail"]
    assert mailbox.emails == []


def test_short_passwords_do_not_use_up_the_tries(server, mailbox):
    ticket = sign_up(server).json()["ticket"]
    for _ in range(TRIES + 1):
        refused = confirm(server, "signup", ticket, mailbox.code, "12345678")
        assert refused.status_code == 422 and "password" in refused.json()["detail"]
    assert confirm(server, "signup", ticket, mailbox.code).status_code == 201


def test_only_the_email_tells_about_an_account(server, mailbox):
    join(server, mailbox)
    asked = sign_up(server, name="Somebody else")
    # The same answer as for everybody else, but there is no code in the email.
    assert asked.status_code == 202 and set(asked.json()) == {"ticket"}
    to, subject, text = mailbox.emails[-1]
    assert to == EMAIL and subject == "You already have an account"
    assert not re.search(r"\b\d{6}\b", subject + text)
    assert NAME not in text


def test_the_same_address_cannot_sign_up_twice(server, mailbox):
    first = sign_up(server).json()["ticket"]
    first_code = mailbox.code
    second = sign_up(server, name="Somebody else").json()["ticket"]
    assert confirm(server, "signup", second, mailbox.code).status_code == 201
    assert confirm(server, "signup", first, first_code).status_code == 409


def test_a_code_works_again_when_the_password_was_refused(server, mailbox):
    ticket = sign_up(server).json()["ticket"]
    refused = confirm(server, "signup", ticket, mailbox.code, "sarakhan")
    assert refused.status_code == 422 and "name or email" in refused.json()["detail"]
    assert confirm(server, "signup", ticket, mailbox.code).status_code == 201
    server.cookies.clear()
    assert "used already" in confirm(server, "signup", ticket, mailbox.code).json()["detail"]


# The check "I'm not a robot"


def test_emails_need_a_solved_puzzle(server, mailbox):
    person = {"name": NAME, "email": EMAIL}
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
    details = {"name": NAME, "email": EMAIL, "proof": proof}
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
    other, _, _ = sign_up(server, "x@lgu.edu.pk").json()["ticket"].partition(".")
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
    assert sign_up(server, "other@lgu.edu.pk").status_code == 202


def test_dots_do_not_help_to_fill_a_mailbox_at_gmail(server, mailbox):
    for email in "sarakhan@gmail.com", "sara.khan@gmail.com", "s.a.r.a.khan@googlemail.com":
        assert sign_up(server, email).status_code == 202
        # The email still goes to the address as it was typed.
        assert mailbox.emails[-1][0] == email
    assert sign_up(server, "sarak.han@gmail.com").status_code == 429
    # For other providers, these are different people.
    for email in "sarakhan@example.com", "sara.khan@example.com", "s.arakhan@example.com":
        assert sign_up(server, email).status_code == 202
    assert sign_up(server, "sarak.han@example.com").status_code == 202


# Forgotten passwords


def test_a_new_password_by_email(server, accounts, mailbox):
    join(server, mailbox)
    old = server.cookies["session"]
    server.cookies.clear()
    asked = forget(server, " Student1@LGU.edu.pk")
    assert asked.status_code == 202 and mailbox.emails[-1][0] == EMAIL
    assert EMAIL not in asked.text
    ticket, code = asked.json()["ticket"], mailbox.code
    assert confirm(server, "reset", ticket, wrong(code), "secret 22").status_code == 422
    assert confirm(server, "reset", ticket, code, "short").status_code == 422
    assert confirm(server, "reset", ticket, code, "secret 22").json()["name"] == NAME
    assert server.post("/api/samples/coins").status_code == 201

    assert accounts.user_of(old) is None
    assert sign_in(server, EMAIL, "secret 11").status_code == 403
    assert sign_in(server, EMAIL, "secret 22").status_code == 200
    again = confirm(server, "reset", ticket, code, "secret 33")
    assert again.status_code == 422 and "used already" in again.json()["detail"]


def test_nobody_learns_who_has_an_account(server, mailbox, fresh):  # noqa: F811
    join(server, mailbox)
    server.cookies.clear()
    emails = EMAIL, "nobody@lgu.edu.pk", "x@lgu.edu.pk"
    answers = [[forget(server, email) for _ in range(4)] for email in emails]
    for tries in answers:
        assert [answer.status_code for answer in tries] == [202, 202, 202, 429]
        assert set(tries[0].json()) == {"ticket"}
        assert tries[3].json() == answers[0][3].json()
    # Three emails in a quarter of an hour, and one of them was the code for signing up.
    assert [to for to, *_ in mailbox.emails] == [EMAIL] * 3
    refused = confirm(server, "reset", answers[2][0].json()["ticket"], "123456")
    assert "not correct" in refused.json()["detail"]
    # What is not an email address cannot have an account, so that is no secret.
    for typed in "admin", "x@gmail", "", "\u0000", NAME:
        refused = forget(server, typed)
        assert refused.status_code == 422 and "complete email" in refused.json()["detail"]
    # Administrators can see why somebody did not get an email.
    notes = [entry["detail"] for entry in fresh.page(1, 100, "signups")["entries"]]
    assert notes.count("There is no such account") == 6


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
    assert forget(client).status_code == 404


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

    refused = smtplib.SMTPRecipientsRefused({"b@lgu.edu.pk": (550, b"")})
    monkeypatch.setattr(FakeGmail, "error", refused)
    failed = sign_up(server, "b@lgu.edu.pk")
    assert failed.status_code == 503 and "could not be sent" in failed.json()["detail"]
    assert "SMTPRecipientsRefused" in caplog.text and "b@lgu" not in caplog.text


@pytest.fixture
def gmail(monkeypatch):
    """Fails with the errors in the list, one after the other, and then works."""

    class Gmail(FakeGmail):
        errors, tries, waited = [], 0, []

        def send_message(self, message):
            Gmail.tries += 1
            if Gmail.errors:
                raise Gmail.errors.pop(0)
            self.sent.append(message)

    monkeypatch.setenv("MAIL_ADDRESS", "project@example.com")
    monkeypatch.setenv("MAIL_APP_PASSWORD", "abcdefgh")
    monkeypatch.setattr(main, "codes", Codes())
    monkeypatch.setattr(robots, "BITS", 3)
    monkeypatch.setattr(mail.smtplib, "SMTP_SSL", Gmail)
    monkeypatch.setattr(mail.time, "sleep", Gmail.waited.append)
    monkeypatch.setattr(FakeGmail, "sent", [])
    return Gmail


def test_an_email_is_tried_again(server, gmail, fresh):  # noqa: F811
    gmail.errors = [TimeoutError(), smtplib.SMTPDataError(451, b"try later")]
    assert sign_up(server).status_code == 202
    assert (gmail.tries, len(gmail.sent), len(gmail.waited)) == (3, 1, 2)
    assert fresh.page(1, 100, "problems")["total"] == 0


@pytest.mark.parametrize(
    ("errors", "tries", "why"),
    [
        ([TimeoutError()] * 9, 3, "Gmail could not be reached"),
        ([smtplib.SMTPServerDisconnected()] * 9, 3, "Gmail could not be reached"),
        ([smtplib.SMTPDataError(451, b"")] * 9, 3, "Gmail refused the email (451)"),
        # These would fail in the same way again.
        ([smtplib.SMTPDataError(550, b"")] * 9, 1, "Gmail refused the email (550)"),
        ([smtplib.SMTPAuthenticationError(535, b"")] * 9, 1, "Gmail refused the app password (535)"),
        ([smtplib.SMTPRecipientsRefused({EMAIL: (550, b"")})], 1, "Gmail refused this address (550)"),
    ],
)
def test_an_email_that_was_given_up_is_not_lost(server, gmail, fresh, errors, tries, why):  # noqa: F811
    gmail.errors = list(errors)
    assert sign_up(server).status_code == 503
    assert gmail.tries == tries
    [entry] = fresh.page(1, 100, "problems")["entries"]
    assert (entry["kind"], entry["person"]) == ("email_failed", f"{NAME} <{EMAIL}>")
    assert (entry["target"], entry["detail"]) == ("code to sign up", why)


def test_nobody_waits_long_for_an_email(server, gmail, monkeypatch):
    """Gmail takes 15 seconds to not answer, so there is only time for one try."""
    now = iter(range(0, 1000, 15))
    monkeypatch.setattr(mail.time, "monotonic", lambda: next(now))
    gmail.errors = [TimeoutError()] * 9
    with pytest.raises(mail.NotSent):
        mail.send(EMAIL, "subject", "text")
    assert gmail.tries == 1


def test_a_lost_code_for_a_new_password_is_noted(server, gmail, fresh):  # noqa: F811
    """Nobody else would know: the answer is the same, so that it does not show who has an account."""
    sign_in(server, "admin", PASSWORD)
    add(server, NAME, email=EMAIL)
    server.cookies.clear()
    good = forget(server)
    gmail.errors = [TimeoutError()] * 9
    bad = forget(server)
    assert (good.status_code, bad.status_code) == (202, 202) and set(bad.json()) == {"ticket"}
    [entry] = fresh.page(1, 100, "problems")["entries"]
    assert (entry["person"], entry["target"]) == (f"{NAME} <{EMAIL}>", "code for a new password")
    codes = [e["detail"] for e in fresh.page(1, 100, "signups")["entries"]]
    assert codes[1] == "" and "could not be sent" in codes[0]


# The file with the accounts

# What the first version wrote. The column "email" was added to it later.
OLD_TABLES = """
CREATE TABLE users (
    id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL, lookup TEXT NOT NULL UNIQUE,
    password TEXT NOT NULL, admin INTEGER NOT NULL, created TEXT NOT NULL
);
CREATE TABLE settings (name TEXT PRIMARY KEY, value TEXT NOT NULL);
"""
EMAILS = """
ALTER TABLE users ADD COLUMN email TEXT;
CREATE UNIQUE INDEX users_email ON users (email);
PRAGMA user_version = 1;
"""


@pytest.mark.parametrize("emails", [False, True])
def test_files_of_older_versions_can_still_be_used(tmp_path, emails):
    path = tmp_path / "accounts.db"
    connection = sqlite3.connect(path)
    connection.executescript(OLD_TABLES + (EMAILS if emails else ""))
    old = [("admin", 1, None), ("teacher", 1, None), ("Fa-23/BSCS/001", 0, EMAIL), ("gone", 0, None)]
    for name, admin, email in old:
        row = [name, name.casefold(), passwords.make_hash(f"{name} secret"), admin, "2026-12-25T00:00:00Z"]
        connection.execute(f"INSERT INTO users VALUES (NULL, ?, ?, ?, ?, ?{', ?' if emails else ''})", row + [email] * emails)
    connection.execute("DELETE FROM users WHERE username = 'gone'")
    connection.execute("INSERT INTO settings VALUES ('key', ?)", ["ab" * 32])
    first = passwords.make_hash(PASSWORD)
    connection.execute("INSERT INTO settings VALUES ('first_password', ?)", [first])
    connection.execute("INSERT INTO settings VALUES ('saves', '123.5 1766620800')")
    connection.commit()
    before = connection.execute("SELECT id, username, password, admin, created FROM users").fetchall()
    connection.close()

    accounts = Accounts(LocalDatabase(path), PASSWORD)
    assert accounts.key() == "ab" * 32
    connection = sqlite3.connect(path)
    after = connection.execute("SELECT id, name, password, admin, created FROM users").fetchall()
    assert after == before
    settings = dict(connection.execute("SELECT name, value FROM settings"))
    assert settings["saves"] == "123.5 1766620800" and settings["first_admin"] == "1"
    tables = connection.execute("SELECT name FROM sqlite_master ORDER BY name").fetchall()
    assert not {"old_users", "users_email"} & {name for (name,) in tables}
    assert connection.execute("PRAGMA integrity_check").fetchone() == ("ok",)

    admin = accounts.sign_in("admin", "admin secret")
    assert admin.id == 1 and admin.admin and accounts.sign_in("admin", PASSWORD) is None
    # Others need an email address now. Administrators can add it.
    assert accounts.sign_in("teacher", "teacher secret") is None
    accounts.update(admin, 2, email="teacher@lgu.edu.pk")
    assert accounts.sign_in("teacher@lgu.edu.pk", "teacher secret").admin
    if emails:
        assert accounts.sign_in(EMAIL, "Fa-23/BSCS/001 secret").id == 3
    # The number of a deleted account is not used again.
    assert accounts.join(NAME, "new@lgu.edu.pk", "secret 11").id == 5


def test_sessions_of_the_last_version_go_on(accounts):  # noqa: F811
    admin = accounts.sign_in("admin", PASSWORD)
    content = accounts.new_token(admin).rpartition(".")[0]
    # The last part was half as long.
    content = content[:-16]
    token = f"{content}.{accounts_module._sign(accounts.key(), content)}"
    assert accounts.user_of(token) == admin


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
    sign_up(client, "other@lgu.edu.pk")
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
        user = people.join(NAME, f"s{number}@lgu.edu.pk", "secret 11")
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
