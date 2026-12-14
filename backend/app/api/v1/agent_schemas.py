import datetime as dt
import uuid
from typing import Annotated

from pydantic import BaseModel, Field

from app.api.v1.config_schemas import Short
from app.api.v1.schemas import Input
from app.modules.agents.service import MAX_DAYS


class TokenIn(Input):
    name: Short
    days: Annotated[int, Field(ge=1, le=MAX_DAYS)] = 30
    allow_writes: bool = False


class TokenOut(BaseModel):
    id: uuid.UUID
    name: str
    owner_name: str
    allow_writes: bool
    issued_at: dt.datetime
    expires_at: dt.datetime
    last_used_at: dt.datetime | None
    state: str  # active, expired or revoked


class NewTokenOut(TokenOut):
    token: str  # shown once


class ToolCallOut(BaseModel):
    occurred_at: dt.datetime
    actor_name: str
    assistant: bool
    tool: str
    outcome: str
    error_code: str | None
