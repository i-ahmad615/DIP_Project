"""Codes sent by email, which prove that an address belongs to the person who typed it.

The server does not store anything until a code was right. Instead, the browser gets a
ticket: what the code is for, with a signature that also covers the code. Without the code
the signature does not fit, and without the key of the server nobody can work out the code.
A second signature, the seal, shows that the ticket was made by this server.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from collections.abc import Iterator
from contextlib import contextmanager

from . import mail
from .accounts import AccountError
from .limits import Limit

LIFETIME = 10 * 60
MINUTES = LIFETIME // 60
TRIES = 5

TEXTS = {
    "signup": (
        "sign up for",
        "Nobody can sign up with your address without this code.",
    ),
    "reset": (
        "choose a new password for",
        "Nobody can change your password without this code.",
    ),
}
# What administrators read about an email that was not sent.
NAMES = {"signup": "code to sign up", "reset": "code for a new password"}
WRONG = "This code is not correct. Look at the newest email, or ask for a new code."
SYSTEM = "Digital Image Enhancement and Analysis System of Lahore Garrison University"


class EmailFailed(AccountError):
    """An email was given up after several tries. ``what`` and ``why`` are for administrators."""

    def __init__(self, what: str, why: str):
        super().__init__("The email could not be sent. Try again later, or contact the admin.", 503)
        self.what = what
        self.why = why


def _mailbox(email: str) -> str:
    """Gmail delivers sara.khan@ and sarakhan@ to the same person, who is then counted once."""
    name, _, domain = email.partition("@")
    if domain in ("gmail.com", "googlemail.com"):
        return f"{name.replace('.', '')}@gmail.com"
    return email


def _sign(key: str, purpose: str, content: str, code: str) -> str:
    text = f"{purpose} {content} {code}".encode(errors="replace")
    return hmac.new(bytes.fromhex(key), text, hashlib.sha256).hexdigest()


def _seal(key: str, ticket: str) -> str:
    return hmac.new(bytes.fromhex(key), f"ticket {ticket}".encode(errors="replace"), "sha256").hexdigest()


class Codes:
    def __init__(self) -> None:
        self._tries = Limit("code-tries", TRIES, LIFETIME)
        self._used = Limit("code-used", 1, LIFETIME)
        # Strangers must not be able to fill a mailbox, or to use up the emails that
        # Gmail sends in a day (500). A whole class can share one network address.
        hour, day = 60 * 60, 24 * 60 * 60
        self._asked = Limit("asked", 3, hour / 4), Limit("asked-day", 8, day)
        self._to_person = Limit("sent", 3, hour / 4), Limit("sent-day", 8, day)
        self._from_address = Limit("from", 100, hour), Limit("from-day", 200, day)
        self._all = Limit("sent-all", 400, day)

    def new(self, key: str, purpose: str, details: dict, address: str) -> tuple[str, str]:
        """A code, and the ticket with these details that belongs to it.

        ``address`` is the network address of the person asking. The limits are the same
        for people without an account, so they do not show who has one.
        """
        if not mail.is_set_up():
            raise AccountError("This server cannot send emails. Contact the admin.", 503)
        person = purpose, _mailbox(details["email"])
        if not all(limit.take(person) for limit in self._asked):
            raise AccountError("You asked for several codes already. Try again later.", 429)
        if not all(limit.take(address) for limit in self._from_address):
            raise AccountError("Too many codes were sent today. Try again later.", 429)
        code = f"{secrets.randbelow(1_000_000):06}"
        # The random part gives every ticket its own count of wrong codes.
        extra = {"expires": int(time.time()) + LIFETIME, "ticket": secrets.token_hex(8)}
        content = base64.urlsafe_b64encode(json.dumps(details | extra).encode()).decode()
        ticket = f"{content}.{_sign(key, purpose, content, code)}"
        return code, f"{ticket}.{_seal(key, ticket)}"

    def _send(self, what: str, email: str, subject: str, text: str) -> None:
        person = _mailbox(email)
        if not all(limit.take(person) for limit in self._to_person) or not self._all.take("all"):
            raise AccountError("Too many emails were sent already. Try again later.", 429)
        try:
            mail.send(email, subject, text)
        except mail.NotSent as error:
            raise EmailFailed(what, str(error)) from error

    def send(self, purpose: str, email: str, code: str) -> None:
        action, warning = TEXTS[purpose]
        self._send(
            NAMES[purpose],
            email,
            f"{code} is your code",
            f"Your code to {action} the {SYSTEM}:\n\n    {code}\n\n"
            f"It is valid for {MINUTES} minutes.\n\n"
            f"If you did not ask for it, ignore this email. {warning}\n",
        )

    def explain_taken(self, email: str) -> None:
        """Instead of a code. Only the owner of the address learns that there is an account."""
        self._send(
            "note about an existing account",
            email,
            "You already have an account",
            f"{SYSTEM}\n\n"
            "There is already an account with your email address.\n\n"
            "Log in with this address. If you do not know the password, choose “Forgot "
            "password?” on the login page.\n\n"
            "If you did not try to sign up, ignore this email.\n",
        )

    @contextmanager
    def using(self, key: str, purpose: str, ticket: str, code: str) -> Iterator[dict]:
        """The details of the ticket, when the code belongs to it.

        A code works only once. But when an error happens while it is used, such as a
        password that is not accepted, it can be used again.
        """
        rest, _, seal = ticket.rpartition(".")
        # Checked first, so that nothing made up is even looked at.
        if not hmac.compare_digest(seal.encode(errors="replace"), _seal(key, rest).encode()):
            raise AccountError("Ask for a new code.")
        content, _, signature = rest.partition(".")
        details = json.loads(base64.urlsafe_b64decode(content))
        if details["expires"] < time.time():
            raise AccountError("This code has expired. Ask for a new one.")
        if not self._tries.take(content):
            raise AccountError("Too many wrong codes. Ask for a new one.", 429)
        expected = _sign(key, purpose, content, "".join(code.split()))
        if not hmac.compare_digest(expected, signature):
            raise AccountError(WRONG)
        if not self._used.take(content):
            raise AccountError("This code was used already. Ask for a new one.")
        try:
            yield details
        except BaseException:
            self._used.give_back(content)
            raise
