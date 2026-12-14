"""Reminders to members: what each gym has switched on, and every message with its outcome."""

import datetime as dt
import uuid
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    SmallInteger,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Kind(StrEnum):
    MEMBERSHIP_EXPIRY = "membership_expiry"
    PAYMENT_DUE = "payment_due"
    CLASS = "class"


class Status(StrEnum):
    PENDING = "pending"  # waiting to be sent, or to be tried again
    SENDING = "sending"
    SENT = "sent"  # accepted by the mail server; bounces are not tracked
    FAILED = "failed"
    CANCELLED = "cancelled"  # no longer due when its turn came


class NotificationSettings(TimestampMixin, Base):
    """One row per gym, once it changes anything. Everything is off until then."""

    __tablename__ = "notification_settings"
    __table_args__ = (
        CheckConstraint("payment_grace_days BETWEEN 0 AND 90", name="grace_valid"),
        CheckConstraint("payment_repeat_days BETWEEN 1 AND 90", name="repeat_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="RESTRICT"), primary_key=True
    )
    membership_expiry: Mapped[bool]
    expiry_days: Mapped[list[int]] = mapped_column(ARRAY(SmallInteger))  # before the end date
    payment_due: Mapped[bool]
    payment_grace_days: Mapped[int] = mapped_column(SmallInteger)
    payment_repeat_days: Mapped[int] = mapped_column(SmallInteger)
    class_updates: Mapped[bool]


class OptOut(Base):
    """A member who asked for no reminders."""

    __tablename__ = "notification_opt_outs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "member_id"], ["members.tenant_id", "members.id"], ondelete="CASCADE"
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    member_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)


class Notification(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "notifications"
    __table_args__ = (
        UniqueConstraint("tenant_id", "dedupe_key"),  # one message per occasion, ever
        ForeignKeyConstraint(
            ["tenant_id", "member_id"], ["members.tenant_id", "members.id"], ondelete="RESTRICT"
        ),
        CheckConstraint(
            "status IN ('pending', 'sending', 'sent', 'failed', 'cancelled')", name="status_valid"
        ),
        Index("ix_notifications_tenant_id_created_at", "tenant_id", "created_at"),
        Index(
            "ix_notifications_waiting",
            "tenant_id",
            "kind",
            "next_attempt_at",
            postgresql_where=text("status = 'pending'"),
        ),
    )

    tenant_id: Mapped[uuid.UUID]
    member_id: Mapped[uuid.UUID]
    kind: Mapped[str] = mapped_column(String(30))
    dedupe_key: Mapped[str] = mapped_column(String(120))
    channel: Mapped[str] = mapped_column(String(10), server_default="email")
    subject: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(10), server_default=Status.PENDING)
    attempts: Mapped[int] = mapped_column(SmallInteger, server_default="0")
    next_attempt_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None] = mapped_column(String(60))
    sent_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))


class AutomationRun(UUIDPrimaryKeyMixin, Base):
    """One call from the scheduler, across all gyms. Counts only."""

    __tablename__ = "automation_runs"
    __table_args__ = (Index("ix_automation_runs_kind_started_at", "kind", "started_at"),)

    kind: Mapped[str] = mapped_column(String(30))
    started_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    queued: Mapped[int] = mapped_column(server_default="0")
    sent: Mapped[int] = mapped_column(server_default="0")
    failed: Mapped[int] = mapped_column(server_default="0")
    cancelled: Mapped[int] = mapped_column(server_default="0")
