"""Staff details, weekly working hours and which trainer looks after which member.

A staff member is a gym user (access module) with a role other than `member`; the roles and
their branches stay there. Nothing here grants access by itself.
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
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Engagement(StrEnum):
    EMPLOYEE = "employee"
    CONTRACTOR = "contractor"
    VOLUNTEER = "volunteer"


class EngagementStatus(StrEnum):
    ACTIVE = "active"
    ON_LEAVE = "on_leave"
    ENDED = "ended"


def _staff_of_same_tenant(column: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["tenant_id", column],
        ["tenant_memberships.tenant_id", "tenant_memberships.id"],
        ondelete="RESTRICT",
    )


class StaffProfile(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "staff_profiles"
    __table_args__ = (
        _staff_of_same_tenant("membership_id"),
        UniqueConstraint("membership_id"),
        CheckConstraint(
            "engagement IN ('employee', 'contractor', 'volunteer')", name="engagement_valid"
        ),
        CheckConstraint(
            "engagement_status IN ('active', 'on_leave', 'ended')", name="status_valid"
        ),
        CheckConstraint("ended_on >= started_on", name="dates_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="RESTRICT"))
    membership_id: Mapped[uuid.UUID]
    phone: Mapped[str | None] = mapped_column(String(30))
    job_title: Mapped[str | None] = mapped_column(String(100))
    engagement: Mapped[str | None] = mapped_column(String(20))
    engagement_status: Mapped[str] = mapped_column(String(20), server_default="active")
    started_on: Mapped[dt.date | None]
    ended_on: Mapped[dt.date | None]
    notes: Mapped[str | None] = mapped_column(String(2000))
    # For trainers.
    bio: Mapped[str | None] = mapped_column(String(2000))
    skills: Mapped[list[str]] = mapped_column(ARRAY(String(100)), server_default=text("'{}'"))
    specialization_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(Uuid), server_default=text("'{}'")
    )


class Shift(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A weekly working period (0 = Monday). The migration forbids one person's from overlapping."""

    __tablename__ = "staff_shifts"
    __table_args__ = (
        _staff_of_same_tenant("membership_id"),
        ForeignKeyConstraint(
            ["tenant_id", "branch_id"], ["branches.tenant_id", "branches.id"], ondelete="RESTRICT"
        ),
        CheckConstraint("weekday BETWEEN 0 AND 6", name="weekday_valid"),
        CheckConstraint(
            "starts_minute >= 0 AND ends_minute <= 1440 AND starts_minute < ends_minute",
            name="times_valid",
        ),
        Index("ix_staff_shifts_tenant_id_branch_id", "tenant_id", "branch_id"),
    )

    tenant_id: Mapped[uuid.UUID]
    membership_id: Mapped[uuid.UUID]
    branch_id: Mapped[uuid.UUID]
    weekday: Mapped[int] = mapped_column(SmallInteger)
    starts_minute: Mapped[int] = mapped_column(SmallInteger)
    ends_minute: Mapped[int] = mapped_column(SmallInteger)


class TrainerAssignment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A member has at most one trainer at a time. Ended rows are the history."""

    __tablename__ = "trainer_assignments"
    __table_args__ = (
        _staff_of_same_tenant("trainer_id"),
        ForeignKeyConstraint(
            ["tenant_id", "member_id"], ["members.tenant_id", "members.id"], ondelete="RESTRICT"
        ),
        CheckConstraint("ended_at >= started_at", name="period_valid"),
        Index(
            "uq_trainer_assignments_current",
            "member_id",
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
        ),
        Index("ix_trainer_assignments_trainer_id", "trainer_id"),
        Index("ix_trainer_assignments_member_id", "member_id"),
    )

    tenant_id: Mapped[uuid.UUID]
    member_id: Mapped[uuid.UUID]
    trainer_id: Mapped[uuid.UUID]  # the trainer's tenant membership
    started_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    assigned_by_name: Mapped[str] = mapped_column(String(200))
    ended_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    ended_by_name: Mapped[str | None] = mapped_column(String(200))
    end_reason: Mapped[str | None] = mapped_column(String(500))
