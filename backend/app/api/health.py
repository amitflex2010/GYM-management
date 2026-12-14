"""Probes. Unversioned, because infrastructure depends on stable paths."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError

from app.core.errors import error_response
from app.db.session import get_engine

router = APIRouter(prefix="/health", tags=["health"])
logger = logging.getLogger(__name__)


@router.get("/live")
def live() -> dict[str, str]:
    """The process is up. Never touches dependencies, so a database outage causes no restarts."""
    return {"status": "ok"}


@router.get("/ready")
def ready(engine: Annotated[Engine, Depends(get_engine)]):
    """The application can serve traffic, which requires the database."""
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError:
        logger.warning("Readiness check failed: database unreachable", exc_info=True)
        return error_response(503, "not_ready", "Database is unavailable.")
    return {"status": "ready", "checks": {"database": "ok"}}
