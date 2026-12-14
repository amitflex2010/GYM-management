"""Sending plain-text email over SMTP."""

import smtplib
import ssl
from email.message import EmailMessage

from app.core.config import get_settings

TIMEOUT_SECONDS = 15


def is_configured() -> bool:
    settings = get_settings()
    return bool(settings.smtp_host and settings.email_from)


def send(to: str, subject: str, body: str) -> None:
    """Returns once the server has accepted the message; raises if it has not."""
    settings = get_settings()
    message = EmailMessage()
    message["From"] = settings.email_from
    message["To"] = to
    # Names typed by people end up in subjects; a line break would start a new header.
    message["Subject"] = " ".join(subject.split())
    message.set_content(body)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=TIMEOUT_SECONDS) as server:
        if settings.smtp_starttls:
            server.starttls(context=ssl.create_default_context())
        if settings.smtp_user:
            server.login(settings.smtp_user, settings.smtp_password.get_secret_value())
        server.send_message(message)
