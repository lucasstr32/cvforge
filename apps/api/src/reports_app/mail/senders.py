"""Send an email by SMTP, or write it to a local outbox folder.

SMTP uses STARTTLS with the default TLS context, so the server's certificate and name are
checked, then logs in. A failure of any kind becomes `EmailNotSent` with no detail: SMTP errors
can carry addresses, and the caller only needs to know the email did not go. Only the error's
type is logged.

The outbox is for local work and tests only (EmailSettings refuses it elsewhere). Each email is
one numbered `.eml` file, plus a copy in `latest.eml`, readable only by their owner, because they
hold a working sign-up link.
"""

import logging
import os
import smtplib
import ssl
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime
from email.message import EmailMessage
from pathlib import Path
from typing import Protocol

from reports_app.config import EmailSettings

logger = logging.getLogger(__name__)

SMTP_PASSWORD_ENV = "SMTP_PASSWORD"
SMTP_TIMEOUT_SECONDS = 10


class EmailNotSent(Exception):
    """The email could not be sent. Carries no detail on purpose."""


class EmailSender(Protocol):
    def send(self, to: str, subject: str, body: str) -> None: ...


class SmtpEmailSender:
    def __init__(self, settings: EmailSettings, password: str) -> None:
        self._settings = settings
        self._password = password

    def __repr__(self) -> str:  # never shows the password
        return f"SmtpEmailSender(host={self._settings.smtp_host!r})"

    def send(self, to: str, subject: str, body: str) -> None:
        message = _message(self._settings.from_address, to, subject, body)
        try:
            with smtplib.SMTP(
                self._settings.smtp_host, self._settings.smtp_port, timeout=SMTP_TIMEOUT_SECONDS
            ) as smtp:
                smtp.starttls(context=ssl.create_default_context())
                smtp.login(self._settings.smtp_username, self._password)
                smtp.send_message(message)
        except (smtplib.SMTPException, OSError) as exc:
            logger.warning("email not sent: %s", type(exc).__name__)
            raise EmailNotSent from None


class OutboxEmailSender:
    """Writes each email to the outbox folder as `0001-2026-11-16_17-05-32.eml`, numbered so the
    highest is the newest, and copies it to `latest.eml`. No address is put in a file name."""

    def __init__(self, settings: EmailSettings) -> None:
        self._settings = settings
        self._folder = Path(settings.outbox_dir)

    def send(self, to: str, subject: str, body: str) -> None:
        data = _message(self._settings.from_address, to, subject, body).as_bytes()
        self._folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y-%m-%d_%H-%M-%S")
        _write_private(self._folder / f"{self._next_number():04d}-{stamp}.eml", data)
        # Replaced in one step, so a reader never sees a half-written latest.eml.
        partial = self._folder / f".latest-{uuid.uuid4().hex}.tmp"
        _write_private(partial, data)
        os.replace(partial, self._folder / "latest.eml")

    def _next_number(self) -> int:
        numbers = [int(p.name[:4]) for p in self._folder.glob("[0-9][0-9][0-9][0-9]-*.eml")]
        return max(numbers, default=0) + 1


def _write_private(path: Path, data: bytes) -> None:
    """Created with owner-only rights, never readable by others even for a moment: each email
    holds a working sign-up link. Refuses to overwrite an existing file."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as file:
        file.write(data)


def make_email_sender(settings: EmailSettings, env: Mapping[str, str]) -> EmailSender:
    if settings.mode == "outbox":
        return OutboxEmailSender(settings)
    password = env.get(SMTP_PASSWORD_ENV) or ""
    if not password:
        raise ValueError(f"{SMTP_PASSWORD_ENV} is not set")
    return SmtpEmailSender(settings, password)


def _message(from_address: str, to: str, subject: str, body: str) -> EmailMessage:
    """Plain text only. The default policy refuses a line break in a header value, so an
    address cannot smuggle in another header (ValueError, before any connection).

    The body is sent as 7-bit text, not quoted-printable: the link line is longer than 78
    characters, and quoted-printable would split it and write `=` as `=3D`, so a link copied
    from the raw file breaks. The bodies are fixed ASCII text with short lines, so 7-bit is
    valid (lines may be up to 998 characters)."""
    message = EmailMessage()
    message["From"] = from_address
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body, cte="7bit")
    return message
