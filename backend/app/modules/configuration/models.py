"""Per-gym settings. Where `branch_id` is NULL the row is the gym-wide default.

Times are minutes after local midnight, so that "until 24:00" can be stored.
"""

import datetime as dt
import uuid
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    LargeBinary,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class LookupCategory(StrEnum):
    PAYMENT_METHOD = "payment_method"
    CLASS_CATEGORY = "class_category"
    TRAINER_SPECIALIZATION = "trainer_specialization"
    EXERCISE_CATEGORY = "exercise_category"
    DOCUMENT_TYPE = "document_type"


_TIMES_VALID = "opens_minute >= 0 AND closes_minute <= 1440 AND opens_minute < closes_minute"


def _branch_of_same_tenant() -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["tenant_id", "branch_id"], ["branches.tenant_id", "branches.id"], ondelete="RESTRICT"
    )


class _TenantScoped(UUIDPrimaryKeyMixin, TimestampMixin):
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="RESTRICT"))


class OpeningHours(_TenantScoped, Base):
    """One opening interval of one weekday (0 = Monday). A day may have several."""

    __tablename__ = "opening_hours"
    __table_args__ = (
        _branch_of_same_tenant(),
        UniqueConstraint(
            "tenant_id", "branch_id", "weekday", "opens_minute", postgresql_nulls_not_distinct=True
        ),
        CheckConstraint("weekday BETWEEN 0 AND 6", name="weekday_valid"),
        CheckConstraint(_TIMES_VALID, name="times_valid"),
    )

    branch_id: Mapped[uuid.UUID | None]
    weekday: Mapped[int] = mapped_column(SmallInteger)
    opens_minute: Mapped[int] = mapped_column(SmallInteger)
    closes_minute: Mapped[int] = mapped_column(SmallInteger)


class Holiday(_TenantScoped, Base):
    """A dated exception to the weekly schedule. No times means closed all day."""

    __tablename__ = "holidays"
    __table_args__ = (
        _branch_of_same_tenant(),
        UniqueConstraint("tenant_id", "branch_id", "date", postgresql_nulls_not_distinct=True),
        CheckConstraint(
            "(opens_minute IS NULL AND closes_minute IS NULL) OR "
            f"(opens_minute IS NOT NULL AND closes_minute IS NOT NULL AND {_TIMES_VALID})",
            name="times_valid",
        ),
    )

    branch_id: Mapped[uuid.UUID | None]
    date: Mapped[dt.date]
    name: Mapped[str] = mapped_column(String(100))
    opens_minute: Mapped[int | None] = mapped_column(SmallInteger)
    closes_minute: Mapped[int | None] = mapped_column(SmallInteger)


class OperatingPolicy(_TenantScoped, Base):
    """NULL means "not set here": fall back to the gym default, then the system default."""

    __tablename__ = "operating_policies"
    __table_args__ = (
        _branch_of_same_tenant(),
        UniqueConstraint("tenant_id", "branch_id", postgresql_nulls_not_distinct=True),
        CheckConstraint("duplicate_checkin_window_minutes BETWEEN 0 AND 1440", name="window_valid"),
        CheckConstraint("membership_grace_days BETWEEN 0 AND 90", name="grace_valid"),
        CheckConstraint("expiry_reminder_days BETWEEN 0 AND 90", name="reminder_valid"),
        CheckConstraint(
            "branch_id IS NULL OR (membership_grace_days IS NULL AND expiry_reminder_days IS NULL)",
            name="membership_rules_are_gym_wide",
        ),
    )

    branch_id: Mapped[uuid.UUID | None]
    checkout_required: Mapped[bool | None]
    duplicate_checkin_window_minutes: Mapped[int | None] = mapped_column(SmallInteger)
    allow_checkin_outside_hours: Mapped[bool | None]
    membership_grace_days: Mapped[int | None] = mapped_column(SmallInteger)
    expiry_reminder_days: Mapped[int | None] = mapped_column(SmallInteger)


class LookupValue(_TenantScoped, Base):
    """Reference data a gym can edit. Never deleted, so history keeps its meaning."""

    __tablename__ = "lookup_values"
    __table_args__ = (
        UniqueConstraint("tenant_id", "category", "code"),
        UniqueConstraint("tenant_id", "id"),  # target for composite foreign keys
        CheckConstraint(
            "category IN ('payment_method', 'class_category', 'trainer_specialization', "
            "'exercise_category', 'document_type')",
            name="category_valid",
        ),
        CheckConstraint("code ~ '^[a-z0-9]+(_[a-z0-9]+)*$'", name="code_format"),
        CheckConstraint("btrim(label) <> ''", name="label_not_blank"),
    )

    category: Mapped[str] = mapped_column(String(40))
    code: Mapped[str] = mapped_column(String(40))
    label: Mapped[str] = mapped_column(String(100))
    sort_order: Mapped[int] = mapped_column(SmallInteger, server_default="0")
    is_active: Mapped[bool] = mapped_column(server_default="true")


class TenantLogo(Base):
    """Small enough to keep in the database, so backups and isolation need nothing extra."""

    __tablename__ = "tenant_logos"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True
    )
    content_type: Mapped[str] = mapped_column(String(30))
    data: Mapped[bytes] = mapped_column(LargeBinary)
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
