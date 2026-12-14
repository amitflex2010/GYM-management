"""Conversations with the assistant. Each belongs to one person in one gym and only they see it."""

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


class Conversation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "assistant_conversations"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        ForeignKeyConstraint(
            ["tenant_id", "membership_id"],
            ["tenant_memberships.tenant_id", "tenant_memberships.id"],
            ondelete="RESTRICT",
        ),
        Index("ix_assistant_conversations_membership_id", "membership_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="RESTRICT"))
    membership_id: Mapped[uuid.UUID]
    title: Mapped[str] = mapped_column(String(80))
    # A change waiting for the person to confirm it: id, tool, arguments, code and summary.
    pending: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))


class ConversationMessage(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "assistant_messages"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "conversation_id"],
            ["assistant_conversations.tenant_id", "assistant_conversations.id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("conversation_id", "position"),
    )

    tenant_id: Mapped[uuid.UUID]
    conversation_id: Mapped[uuid.UUID]
    position: Mapped[int]
    kind: Mapped[str] = mapped_column(String(10))  # human, ai or tool
    data: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
