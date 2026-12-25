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
WRONG = "This code is not correct. Look at the newest email, or ask for a new code."
SYSTEM = "Digital Image Enhancement and Analysis System of Lahore Garrison University"


def _sign(key: str, purpose: str, content: str, code: str) -> str:
    text = f"{purpose} {content} {code}".encode(errors="replace")
    return hmac.new(bytes.fromhex(key), text, hashlib.sha256).hexdigest()


def _seal(key: str, ticket: str) -> str:
    return hmac.new(bytes.fromhex(key), f"seal {ticket}".encode(errors="replace"), "sha256").hexdigest()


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
        person = purpose, details["name"]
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

    def _send(self, email: str, subject: str, text: str) -> None:
        if not all(limit.take(email) for limit in self._to_person) or not self._all.take("all"):
            raise AccountError("Too many emails were sent already. Try again later.", 429)
        try:
            mail.send(email, subject, text)
        except mail.NotSent as error:
            text = "The email could not be sent. Try again later, or contact the admin."
            raise AccountError(text, 503) from error

    def send(self, purpose: str, email: str, code: str) -> None:
        action, warning = TEXTS[purpose]
        self._send(
            email,
            f"{code} is your code",
            f"Your code to {action} the {SYSTEM}:\n\n    {code}\n\n"
            f"It is valid for {MINUTES} minutes.\n\n"
            f"If you did not ask for it, ignore this email. {warning}\n",
        )

    def explain_taken(self, email: str, roll: str, is_owner: bool) -> None:
        """Instead of a code. Only the owner of the address learns that there is an account."""
        if is_owner:
            subject = "You already have an account"
            text = (
                f"There is already an account with your email address. Its username is {roll}.\n\n"
                "Log in with it. If you do not know the password, choose “Forgot password?” on "
                "the login page."
            )
        else:
            subject = "This roll number already has an account"
            text = (
                f"There is already an account with the roll number {roll}, but not with "
                "your email address.\n\nCheck the roll number. If it is yours, contact the admin with "
                "the link on the login page."
            )
        ending = "If you did not try to sign up, ignore this email."
        self._send(email, subject, f"{SYSTEM}\n\n{text}\n\n{ending}\n")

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
