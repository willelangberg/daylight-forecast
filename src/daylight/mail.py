"""Send the weekly message by email through Gmail SMTP.

Credentials come from environment variables, never from files in the repository:

    GMAIL_ADDRESS        the Gmail account that sends
    GMAIL_APP_PASSWORD   an app password for it (needs 2-step verification)

Recipients come from recipients.txt in the project folder (git ignores it), or from the
DAYLIGHT_RECIPIENTS environment variable with the same lines (used by GitHub Actions,
where the local file does not exist). One recipient per line:

    address, city, language          # city and language are optional
    anna@example.com, Stockholm, sv
    ben@example.com                  # first city in config.toml, English
"""

from __future__ import annotations

import os
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path
from typing import Callable

from .config import PROJECT_ROOT

SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 465
RECIPIENTS_FILE = PROJECT_ROOT / "recipients.txt"
RECIPIENTS_ENV = "DAYLIGHT_RECIPIENTS"


class MailError(Exception):
    """Email could not be sent, or is not set up."""


@dataclass(frozen=True)
class Recipient:
    address: str
    city: str | None = None  # None: the first city in the config
    lang: str = "en"


def parse_recipients(text: str) -> list[Recipient]:
    recipients = []
    for number, line in enumerate(text.splitlines(), 1):
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        parts = [p.strip() for p in line.split(",")]
        if "@" not in parts[0] or len(parts) > 3:
            raise MailError(f"Recipient line {number} should be 'address, city, language': {line!r}")
        recipients.append(Recipient(
            address=parts[0],
            city=parts[1] if len(parts) > 1 and parts[1] else None,
            lang=parts[2] if len(parts) > 2 and parts[2] else "en",
        ))
    return recipients


def load_recipients(path: Path = RECIPIENTS_FILE, env: dict[str, str] | None = None) -> list[Recipient]:
    """Read recipients from the environment variable if set, otherwise from the file."""
    env = os.environ if env is None else env
    if env.get(RECIPIENTS_ENV, "").strip():
        return parse_recipients(env[RECIPIENTS_ENV])
    if path.exists():
        return parse_recipients(path.read_text(encoding="utf-8"))
    raise MailError(
        f"No recipients: create {path.name} (see recipients.example.txt) or set {RECIPIENTS_ENV}."
    )


def to_plain_text(markdown: str) -> tuple[str, str]:
    """Split the message into a subject (its title) and a plain-text body."""
    text = markdown.replace("**", "")
    title, _, body = text.partition("\n")
    return title.strip(), body.strip() + "\n"


def build_email(sender: str, recipient: str, markdown: str) -> EmailMessage:
    subject, body = to_plain_text(markdown)
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = recipient  # one recipient per email, so addresses are not shared
    msg["Subject"] = subject
    msg.set_content(body)
    return msg


def send(
    emails: list[tuple[str, str]],
    env: dict[str, str] | None = None,
    smtp_factory: Callable[..., smtplib.SMTP_SSL] = smtplib.SMTP_SSL,
) -> int:
    """Send (address, markdown message) pairs over one SMTP connection. Returns the count."""
    env = os.environ if env is None else env
    sender, password = env.get("GMAIL_ADDRESS"), env.get("GMAIL_APP_PASSWORD")
    if not sender or not password:
        raise MailError("Set GMAIL_ADDRESS and GMAIL_APP_PASSWORD to send email.")
    try:
        with smtp_factory(SMTP_HOST, SMTP_PORT, context=ssl.create_default_context(), timeout=30) as smtp:
            smtp.login(sender, password)
            for address, markdown in emails:
                smtp.send_message(build_email(sender, address, markdown))
    except (smtplib.SMTPException, OSError) as e:
        raise MailError(f"Sending through {SMTP_HOST} failed: {e}") from e
    return len(emails)
