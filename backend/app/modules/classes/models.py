"""Class types, scheduled sessions and members' bookings.

Dates and times of a session are those of the branch's clock. Sessions and bookings are never
deleted: they are cancelled, so history stays complete.
"""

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
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class SessionStatus(StrEnum):
    SCHEDULED = "scheduled"
    CANCELLED = "cancelled"


class BookingStatus(StrEnum):
    BOOKED = "booked"
    WAITLISTED = "waitlisted"
    ATTENDED = "attended"
    NO_SHOW = "no_show"
    CANCELLED = "cancelled"


# Statuses that occupy one of the session's places.
HOLDS_PLACE = (BookingStatus.BOOKED, BookingStatus.ATTENDED, BookingStatus.NO_SHOW)


def _same_tenant(column: str, table: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["tenant_id", column], [f"{table}.tenant_id", f"{table}.id"], ondelete="RESTRICT"
    )


class ClassSettings(TimestampMixin, Base):
    """One row per gym, once it changes a booking rule. Defaults are in the service."""

    __tablename__ = "class_settings"
    __table_args__ = (
        CheckConstraint("booking_days_ahead BETWEEN 0 AND 366", name="ahead_valid"),
        CheckConstraint("cancel_cutoff_minutes BETWEEN 0 AND 10080", name="cutoff_valid"),
        CheckConstraint("max_upcoming BETWEEN 1 AND 100", name="upcoming_valid"),
        CheckConstraint("max_per_day BETWEEN 1 AND 20", name="per_day_valid"),
        CheckConstraint("waitlist_size BETWEEN 0 AND 100", name="waitlist_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="RESTRICT"), primary_key=True
    )
    booking_days_ahead: Mapped[int] = mapped_column(SmallInteger)
    cancel_cutoff_minutes: Mapped[int]
    max_upcoming: Mapped[int] = mapped_column(SmallInteger)
    max_per_day: Mapped[int] = mapped_column(SmallInteger)
    waitlist_size: Mapped[int] = mapped_column(SmallInteger)


class ClassType(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "class_types"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        _same_tenant("category_id", "lookup_values"),
        Index("uq_class_types_tenant_id_name", "tenant_id", text("lower(name)"), unique=True),
        CheckConstraint("duration_minutes BETWEEN 5 AND 480", name="duration_valid"),
        CheckConstraint("capacity BETWEEN 1 AND 500", name="capacity_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="RESTRICT"))
    name: Mapped[str] = mapped_column(String(100))
    category_id: Mapped[uuid.UUID | None]
    description: Mapped[str | None] = mapped_column(String(1000))
    duration_minutes: Mapped[int] = mapped_column(SmallInteger)
    capacity: Mapped[int] = mapped_column(SmallInteger)  # offered when scheduling
    is_active: Mapped[bool] = mapped_column(server_default="true")


class ClassSession(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One class on one date. The migration stops a trainer or room being in two at once."""

    __tablename__ = "class_sessions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        _same_tenant("class_type_id", "class_types"),
        _same_tenant("branch_id", "branches"),
        _same_tenant("trainer_id", "tenant_memberships"),
        CheckConstraint(
            "starts_minute >= 0 AND ends_minute <= 1440 AND starts_minute < ends_minute",
            name="times_valid",
        ),
        CheckConstraint("capacity BETWEEN 1 AND 500", name="capacity_valid"),
        CheckConstraint("status IN ('scheduled', 'cancelled')", name="status_valid"),
        Index("ix_class_sessions_branch_id_date", "branch_id", "date"),
        Index("ix_class_sessions_trainer_id_date", "trainer_id", "date"),
    )

    tenant_id: Mapped[uuid.UUID]
    class_type_id: Mapped[uuid.UUID]
    branch_id: Mapped[uuid.UUID]
    trainer_id: Mapped[uuid.UUID]  # the trainer's tenant membership
    room: Mapped[str | None] = mapped_column(String(100))
    date: Mapped[dt.date]
    starts_minute: Mapped[int] = mapped_column(SmallInteger)
    ends_minute: Mapped[int] = mapped_column(SmallInteger)
    capacity: Mapped[int] = mapped_column(SmallInteger)
    series_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)  # shared by a weekly repeat
    status: Mapped[str] = mapped_column(String(20), server_default=SessionStatus.SCHEDULED)
    cancel_reason: Mapped[str | None] = mapped_column(String(500))


class Booking(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "class_bookings"
    __table_args__ = (
        _same_tenant("session_id", "class_sessions"),
        _same_tenant("member_id", "members"),
        CheckConstraint(
            "status IN ('booked', 'waitlisted', 'attended', 'no_show', 'cancelled')",
            name="status_valid",
        ),
        Index(
            "uq_class_bookings_live",
            "session_id",
            "member_id",
            unique=True,
            postgresql_where=text("status <> 'cancelled'"),
        ),
        Index("ix_class_bookings_member_id", "member_id"),
        Index("ix_class_bookings_session_id", "session_id"),
    )

    tenant_id: Mapped[uuid.UUID]
    session_id: Mapped[uuid.UUID]
    member_id: Mapped[uuid.UUID]
    status: Mapped[str] = mapped_column(String(20))
    queued_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))  # waitlist order
    booked_by_name: Mapped[str] = mapped_column(String(200))
    promoted_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_by_name: Mapped[str | None] = mapped_column(String(200))
    cancel_reason: Mapped[str | None] = mapped_column(String(500))
    late_cancel: Mapped[bool] = mapped_column(server_default="false")
    marked_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    marked_by_name: Mapped[str | None] = mapped_column(String(200))
