"""Delivery of account links: by email when it is configured, else to the local log."""

import logging
from typing import Protocol

from fastapi import BackgroundTasks

from app.core import email as mail
from app.core.config import get_settings

logger = logging.getLogger(__name__)


class Notifier(Protocol):
    def send_link(self, email: str, subject: str, path: str, token: str) -> None: ...


class LogNotifier:
    def send_link(self, email: str, subject: str, path: str, token: str) -> None:
        settings = get_settings()
        if settings.environment == "production":
            # A link in a production log would let anyone reading logs take over the account.
            logger.error("No email delivery is configured; account link was not sent")
            return
        logger.warning("LOCAL ONLY - %s for %s: %s", subject, email, _link(path, token))


def _link(path: str, token: str) -> str:
    # The token is in the URL fragment, which browsers never send to a server.
    return f"{get_settings().frontend_url.rstrip('/')}/#/{path}?token={token}"


def _deliver(to: str, subject: str, body: str) -> None:
    try:
        mail.send(to, subject, body)
    except Exception as error:
        # The type only: a mail server's message can repeat the address.
        logger.error("Account email was not sent: %s", type(error).__name__)


class EmailNotifier:
    """Sends after the response, so timing does not reveal whether an account exists."""

    def __init__(self, background: BackgroundTasks):
        self.background = background

    def send_link(self, email: str, subject: str, path: str, token: str) -> None:
        body = (
            f"{subject}\n\nOpen this link to continue:\n{_link(path, token)}\n\n"
            "If you did not expect this, ignore this email."
        )
        self.background.add_task(_deliver, email, subject, body)


def get_notifier(background: BackgroundTasks) -> Notifier:
    return EmailNotifier(background) if mail.is_configured() else LogNotifier()
