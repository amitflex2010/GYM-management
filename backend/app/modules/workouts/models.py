"""The exercise library, workout plans, who follows which plan, and what they did.

A plan's days are never edited in place: each change is a new version. An assignment points at
one version, so what a member was told to do stays readable. Nothing here is deleted.
"""

import datetime as dt
import uuid
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    SmallInteger,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


def _same_tenant(column: str, table: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["tenant_id", column], [f"{table}.tenant_id", f"{table}.id"], ondelete="RESTRICT"
    )


class _Owned(UUIDPrimaryKeyMixin, TimestampMixin):
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="RESTRICT"))


class _Voidable:
    """A record entered by mistake is voided, not removed."""

    recorded_by_name: Mapped[str] = mapped_column(String(200))
    cancelled_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_by_name: Mapped[str | None] = mapped_column(String(200))
    cancel_reason: Mapped[str | None] = mapped_column(String(500))


class Exercise(_Owned, Base):
    __tablename__ = "exercises"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        _same_tenant("category_id", "lookup_values"),
        _same_tenant("created_by_id", "tenant_memberships"),
        Index("uq_exercises_tenant_id_name", "tenant_id", text("lower(name)"), unique=True),
    )

    name: Mapped[str] = mapped_column(String(100))
    category_id: Mapped[uuid.UUID | None]
    instructions: Mapped[str | None] = mapped_column(String(4000))
    media_url: Mapped[str | None] = mapped_column(String(200))  # a link; files are not stored
    created_by_id: Mapped[uuid.UUID]
    is_active: Mapped[bool] = mapped_column(server_default="true")


class WorkoutPlan(_Owned, Base):
    __tablename__ = "workout_plans"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        _same_tenant("created_by_id", "tenant_memberships"),
        Index("uq_workout_plans_tenant_id_name", "tenant_id", text("lower(name)"), unique=True),
    )

    name: Mapped[str] = mapped_column(String(100))
    goal: Mapped[str | None] = mapped_column(String(1000))
    created_by_id: Mapped[uuid.UUID]
    is_active: Mapped[bool] = mapped_column(server_default="true")


class PlanVersion(_Owned, Base):
    __tablename__ = "workout_plan_versions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        UniqueConstraint("plan_id", "number"),
        _same_tenant("plan_id", "workout_plans"),
    )

    plan_id: Mapped[uuid.UUID]
    number: Mapped[int]
    days: Mapped[list] = mapped_column(JSONB)
    created_by_name: Mapped[str] = mapped_column(String(200))


class PlanAssignment(_Owned, Base):
    """A member follows at most one plan at a time. Ended rows are the history."""

    __tablename__ = "workout_assignments"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        _same_tenant("member_id", "members"),
        _same_tenant("version_id", "workout_plan_versions"),
        CheckConstraint("ended_at >= started_at", name="period_valid"),
        Index(
            "uq_workout_assignments_current",
            "member_id",
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
        ),
        Index("ix_workout_assignments_member_id", "member_id"),
    )

    member_id: Mapped[uuid.UUID]
    version_id: Mapped[uuid.UUID]
    started_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    assigned_by_name: Mapped[str] = mapped_column(String(200))
    ended_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    ended_by_name: Mapped[str | None] = mapped_column(String(200))
    end_reason: Mapped[str | None] = mapped_column(String(500))


class WorkoutLog(_Owned, _Voidable, Base):
    """One day of a plan, done on one date."""

    __tablename__ = "workout_logs"
    __table_args__ = (
        _same_tenant("member_id", "members"),
        _same_tenant("assignment_id", "workout_assignments"),
        CheckConstraint("exercises_done BETWEEN 0 AND exercises_total", name="done_within_total"),
        CheckConstraint("effort BETWEEN 1 AND 5", name="effort_valid"),
        Index(
            "uq_workout_logs_once",
            "assignment_id",
            "performed_on",
            "day_number",
            unique=True,
            postgresql_where=text("cancelled_at IS NULL"),
        ),
        Index("ix_workout_logs_member_id_performed_on", "member_id", "performed_on"),
    )

    member_id: Mapped[uuid.UUID]
    assignment_id: Mapped[uuid.UUID]
    day_number: Mapped[int] = mapped_column(SmallInteger)  # from 1
    day_name: Mapped[str] = mapped_column(String(100))
    performed_on: Mapped[dt.date]
    exercises_done: Mapped[int] = mapped_column(SmallInteger)
    exercises_total: Mapped[int] = mapped_column(SmallInteger)
    skipped: Mapped[list] = mapped_column(JSONB)  # names of the exercises not done
    effort: Mapped[int | None] = mapped_column(SmallInteger)  # how hard it felt, 1 to 5
    feedback: Mapped[str | None] = mapped_column(String(1000))


MEASURES = (
    "weight_kg",
    "body_fat_percent",
    "waist_cm",
    "chest_cm",
    "hips_cm",
    "arm_cm",
    "thigh_cm",
)


class Measurement(_Owned, _Voidable, Base):
    __tablename__ = "body_measurements"
    __table_args__ = (
        _same_tenant("member_id", "members"),
        CheckConstraint(f"num_nonnulls({', '.join(MEASURES)}) > 0", name="something_measured"),
        Index("ix_body_measurements_member_id_measured_on", "member_id", "measured_on"),
    )

    member_id: Mapped[uuid.UUID]
    measured_on: Mapped[dt.date]
    weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(5, 1))
    body_fat_percent: Mapped[Decimal | None] = mapped_column(Numeric(4, 1))
    waist_cm: Mapped[Decimal | None] = mapped_column(Numeric(5, 1))
    chest_cm: Mapped[Decimal | None] = mapped_column(Numeric(5, 1))
    hips_cm: Mapped[Decimal | None] = mapped_column(Numeric(5, 1))
    arm_cm: Mapped[Decimal | None] = mapped_column(Numeric(5, 1))
    thigh_cm: Mapped[Decimal | None] = mapped_column(Numeric(5, 1))
    notes: Mapped[str | None] = mapped_column(String(500))
