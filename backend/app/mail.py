"""Sends emails from a Gmail account.

The account comes from the environment variables ``MAIL_ADDRESS`` and
``MAIL_APP_PASSWORD``. Google calls the second one an app password.
"""

from __future__ import annotations

import logging
import os
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid

SERVER, PORT = "smtp.gmail.com", 465
SENDER = "LGU Image Enhancement"

log = logging.getLogger(__name__)


class NotSent(Exception):
    """The email could not be sent."""


def _account() -> tuple[str, str]:
    # Google shows the password in four groups with spaces, which do not belong to it.
    password = "".join(os.environ.get("MAIL_APP_PASSWORD", "").split())
    return os.environ.get("MAIL_ADDRESS", "").strip(), password


def is_set_up() -> bool:
    return all(_account())


def send(to: str, subject: str, text: str) -> None:
    address, password = _account()
    message = EmailMessage()
    message["From"] = formataddr((SENDER, address))
    message["To"] = to
    message["Subject"] = subject
    message["Date"] = formatdate()
    message["Message-ID"] = make_msgid(domain=address.rpartition("@")[2])
    message["Auto-Submitted"] = "auto-generated"
    message.set_content(text)
    try:
        context = ssl.create_default_context()
        with smtplib.SMTP_SSL(SERVER, PORT, timeout=15, context=context) as server:
            server.login(address, password)
            server.send_message(message)
    except (OSError, smtplib.SMTPException) as error:
        # Without the text of the error, because it can contain the address of a person.
        code = getattr(error, "smtp_code", "")
        log.error("An email could not be sent: %s %s", type(error).__name__, code)
        raise NotSent from error
