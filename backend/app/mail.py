"""Sends emails from a Gmail account.

The account comes from the environment variables ``MAIL_ADDRESS`` and
``MAIL_APP_PASSWORD``. Google calls the second one an app password.
"""

from __future__ import annotations

import logging
import os
import random
import smtplib
import ssl
import time
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid

SERVER, PORT = "smtp.gmail.com", 465
SENDER = "LGU Image Enhancement"
# Seconds to wait before another try, and after which there is no further one. Somebody who
# signs up is waiting for the answer.
PAUSES = (1, 3)
TRY_FOR = 12

log = logging.getLogger(__name__)


class NotSent(Exception):
    """The email could not be sent. The message is for administrators, without addresses."""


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
    started = time.monotonic()
    for pause in (*PAUSES, None):
        try:
            context = ssl.create_default_context()
            with smtplib.SMTP_SSL(SERVER, PORT, timeout=15, context=context) as server:
                server.login(address, password)
                server.send_message(message)
            return
        except (OSError, smtplib.SMTPException) as error:
            code = _code_of(error)
            is_last = pause is None or time.monotonic() - started > TRY_FOR
            # From 500 on, Gmail means it. Below that, and without an answer, it can still work.
            if is_last or code >= 500:
                # Without the text of the error, because it can contain the address of a person.
                log.error("An email could not be sent: %s %s", type(error).__name__, code or "")
                raise NotSent(_reason(error, code)) from error
        time.sleep(pause + random.uniform(0, 0.5))


def _code_of(error: Exception) -> int:
    """The number that Gmail answered with, or 0 when it did not answer."""
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        return max((code for code, _ in error.recipients.values()), default=0)
    return getattr(error, "smtp_code", 0)


def _reason(error: Exception, code: int) -> str:
    if isinstance(error, smtplib.SMTPAuthenticationError):
        return f"Gmail refused the app password ({code})"
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        return f"Gmail refused this address ({code})"
    return f"Gmail refused the email ({code})" if code else "Gmail could not be reached"
