"""Codes sent by email, which prove that an address belongs to the person who typed it.

The server does not store anything until a code was right. Instead, the browser gets a
ticket: what the code is for, with a signature that also covers the code. Without the code
the signature does not fit, and without the key of the server nobody can work out the code.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import secrets
import time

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


def _sign(key: str, purpose: str, content: str, code: str) -> str:
    text = f"{purpose} {content} {code}".encode(errors="replace")
    return hmac.new(bytes.fromhex(key), text, hashlib.sha256).hexdigest()


class Codes:
    def __init__(self) -> None:
        self._tries = Limit(TRIES, LIFETIME)
        # Strangers must not be able to fill a mailbox, or to use up the emails that
        # Gmail sends in a day (500). A whole class can share one network address.
        self._to_person = Limit(3, 15 * 60), Limit(8, 24 * 60 * 60)
        self._from_address = Limit(100, 60 * 60)
        self._all = Limit(400, 24 * 60 * 60)

    def send(self, key: str, purpose: str, email: str, address: str, details: dict) -> str:
        """Send a new code to ``email``. Returns the ticket with these details.

        ``address`` is the network address of the person asking.
        """
        if not mail.is_set_up():
            raise AccountError("This server cannot send emails. Contact the admin.", 503)
        if not all(limit.take(email) for limit in self._to_person):
            text = "Several codes were sent to this address already. Try again later."
            raise AccountError(text, 429)
        if not self._from_address.take(address) or not self._all.take(""):
            raise AccountError("Too many codes were sent today. Try again later.", 429)
        code = f"{secrets.randbelow(1_000_000):06}"
        action, warning = TEXTS[purpose]
        try:
            mail.send(
                email,
                f"{code} is your code",
                f"Your code to {action} the Digital Image Enhancement and Analysis System of "
                f"Lahore Garrison University:\n\n    {code}\n\n"
                f"It is valid for {MINUTES} minutes.\n\n"
                f"If you did not ask for it, ignore this email. {warning}\n",
            )
        except mail.NotSent as error:
            text = "The email could not be sent. Try again later, or contact the admin."
            raise AccountError(text, 503) from error
        # The random part gives every ticket its own count of wrong codes.
        extra = {"expires": int(time.time()) + LIFETIME, "ticket": secrets.token_hex(8)}
        content = base64.urlsafe_b64encode(json.dumps(details | extra).encode()).decode()
        return f"{content}.{_sign(key, purpose, content, code)}"

    def check(self, key: str, purpose: str, ticket: str, code: str) -> dict:
        """The details of the ticket, when the code belongs to it."""
        content, _, signature = ticket.rpartition(".")
        try:
            details = json.loads(base64.urlsafe_b64decode(content))
            expired = details["expires"] < time.time()
        except (binascii.Error, ValueError, KeyError, TypeError) as error:
            raise AccountError("Ask for a new code.") from error
        if expired:
            raise AccountError("This code has expired. Ask for a new one.")
        if not self._tries.take(content):
            raise AccountError("Too many wrong codes. Ask for a new one.", 429)
        code = "".join(code.split())
        expected = _sign(key, purpose, content, code)
        if not hmac.compare_digest(expected.encode(), signature.encode(errors="replace")):
            raise AccountError("This code is not correct.")
        return details
