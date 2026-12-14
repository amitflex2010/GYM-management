"""Plans a gym sells, and the subscriptions members hold.

"Membership" already means a user's link to a gym (access module), so a member's purchase is a
`Subscription` here. A subscription copies the plan's terms when sold: later edits to the plan
never change it.
"""

import datetime as dt
import uuid
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class DurationUnit(StrEnum):
    DAYS = "days"
    MONTHS = "months"


class SubscriptionKind(StrEnum):
    NEW = "new"
    RENEWAL = "renewal"
    CHANGE = "change"  # upgrade or downgrade


class EndedAs(StrEnum):
    CANCELLED = "cancelled"
    CHANGED = "changed"


class _Terms:
    """What is sold. An empty `branch_ids` means every branch."""

    duration_value: Mapped[int]
    duration_unit: Mapped[str] = mapped_column(String(10))
    benefits: Mapped[list[str]] = mapped_column(ARRAY(String(200)), server_default=text("'{}'"))
    branch_ids: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(Uuid), server_default=text("'{}'"))
    freeze_days_allowed: Mapped[int] = mapped_column(server_default="0")


class MembershipPlan(UUIDPrimaryKeyMixin, TimestampMixin, _Terms, Base):
    __tablename__ = "membership_plans"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        Index("uq_membership_plans_tenant_id_name", "tenant_id", text("lower(name)"), unique=True),
        CheckConstraint("duration_unit IN ('days', 'months')", name="unit_valid"),
        CheckConstraint("duration_value > 0", name="duration_positive"),
        CheckConstraint("price >= 0", name="price_not_negative"),
        CheckConstraint("freeze_days_allowed >= 0", name="freeze_not_negative"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="RESTRICT"))
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(String(1000))
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2))  # in the gym's currency
    is_active: Mapped[bool] = mapped_column(server_default="true")


class Subscription(UUIDPrimaryKeyMixin, TimestampMixin, _Terms, Base):
    """Both dates are inclusive. The status is derived from them, never stored.

    The migration adds an exclusion constraint: a member's subscriptions that have not been
    ended early cannot overlap.
    """

    __tablename__ = "subscriptions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "member_id"], ["members.tenant_id", "members.id"], ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "plan_id"],
            ["membership_plans.tenant_id", "membership_plans.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(["previous_id"], ["subscriptions.id"], ondelete="RESTRICT"),
        UniqueConstraint("tenant_id", "id"),
        CheckConstraint("end_date >= start_date", name="period_valid"),
        CheckConstraint("kind IN ('new', 'renewal', 'change')", name="kind_valid"),
        CheckConstraint("(ended_on IS NULL) = (ended_as IS NULL)", name="ending_complete"),
        CheckConstraint("ended_as IN ('cancelled', 'changed')", name="ended_as_valid"),
        CheckConstraint("price >= 0", name="price_not_negative"),
        Index("ix_subscriptions_member_id", "member_id"),
        Index("ix_subscriptions_tenant_id_end_date", "tenant_id", "end_date"),
    )

    tenant_id: Mapped[uuid.UUID]
    member_id: Mapped[uuid.UUID]
    plan_id: Mapped[uuid.UUID]
    previous_id: Mapped[uuid.UUID | None]
    kind: Mapped[str] = mapped_column(String(10))
    plan_name: Mapped[str] = mapped_column(String(100))
    list_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2))  # agreed; billing uses this
    currency: Mapped[str] = mapped_column(String(3))
    start_date: Mapped[dt.date]
    end_date: Mapped[dt.date]  # moved by freezes and extensions
    sold_end_date: Mapped[dt.date]
    suspended_on: Mapped[dt.date | None]
    ended_on: Mapped[dt.date | None]  # no access from this day
    ended_as: Mapped[str | None] = mapped_column(String(10))

    freezes: Mapped[list["Freeze"]] = relationship(
        cascade="all, delete-orphan", order_by="Freeze.start_date", lazy="selectin"
    )


class Freeze(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "subscription_freezes"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "subscription_id"],
            ["subscriptions.tenant_id", "subscriptions.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("end_date >= start_date", name="period_valid"),
        Index("ix_subscription_freezes_subscription_id", "subscription_id"),
    )

    tenant_id: Mapped[uuid.UUID]
    subscription_id: Mapped[uuid.UUID]
    start_date: Mapped[dt.date]
    end_date: Mapped[dt.date]
    reason: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
