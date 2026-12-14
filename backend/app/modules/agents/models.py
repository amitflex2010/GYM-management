"""Access tokens for AI agents, what they asked for, and actions waiting to be confirmed."""

import datetime as dt
import uuid

from sqlalchemy import (
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


def _same_tenant(column: str, table: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["tenant_id", column], [f"{table}.tenant_id", f"{table}.id"], ondelete="RESTRICT"
    )


class AccessToken(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Lets a program act as one staff member in one gym. Only the token's hash is kept."""

    __tablename__ = "agent_tokens"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        UniqueConstraint("token_hash"),
        _same_tenant("membership_id", "tenant_memberships"),
        Index("ix_agent_tokens_membership_id", "membership_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="RESTRICT"))
    membership_id: Mapped[uuid.UUID]
    name: Mapped[str] = mapped_column(String(100))
    token_hash: Mapped[str] = mapped_column(String(64))
    allow_writes: Mapped[bool] = mapped_column(server_default="false")
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    issued_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by_name: Mapped[str | None] = mapped_column(String(200))


class ToolCall(UUIDPrimaryKeyMixin, Base):
    """Append-only audit. Arguments are identifiers and dates, never names or search text."""

    __tablename__ = "agent_tool_calls"
    __table_args__ = (
        _same_tenant("token_id", "agent_tokens"),
        _same_tenant("membership_id", "tenant_memberships"),
        Index("ix_agent_tool_calls_membership_id_occurred_at", "membership_id", "occurred_at"),
        Index("ix_agent_tool_calls_tenant_id_occurred_at", "tenant_id", "occurred_at"),
        Index("ix_agent_tool_calls_token_id_occurred_at", "token_id", "occurred_at"),
    )

    tenant_id: Mapped[uuid.UUID]
    token_id: Mapped[uuid.UUID | None]  # None: the in-app assistant
    membership_id: Mapped[uuid.UUID]
    actor_name: Mapped[str] = mapped_column(String(200))
    tool: Mapped[str] = mapped_column(String(60))
    arguments: Mapped[dict] = mapped_column(JSONB)
    outcome: Mapped[str] = mapped_column(String(20))  # ok, preview, refused, denied, error
    error_code: Mapped[str | None] = mapped_column(String(60))
    occurred_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))


class PendingAction(UUIDPrimaryKeyMixin, Base):
    """A change that was described to the client and may now be confirmed, once."""

    __tablename__ = "agent_pending_actions"
    __table_args__ = (
        _same_tenant("token_id", "agent_tokens"),
        _same_tenant("membership_id", "tenant_memberships"),
        UniqueConstraint("code_hash"),
        Index("ix_agent_pending_actions_token_id", "token_id"),
    )

    tenant_id: Mapped[uuid.UUID]
    token_id: Mapped[uuid.UUID | None]
    membership_id: Mapped[uuid.UUID]
    code_hash: Mapped[str] = mapped_column(String(64))
    tool: Mapped[str] = mapped_column(String(60))
    arguments: Mapped[dict] = mapped_column(JSONB)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
