"""Delivery of account links. Email arrives in Sprint 13; until then links go to the local log."""

import logging
from typing import Protocol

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
        # The token is in the URL fragment, which browsers never send to a server.
        url = f"{settings.frontend_url.rstrip('/')}/#/{path}?token={token}"
        logger.warning("LOCAL ONLY - %s for %s: %s", subject, email, url)


def get_notifier() -> Notifier:
    return LogNotifier()
