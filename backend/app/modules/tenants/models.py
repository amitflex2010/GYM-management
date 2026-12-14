"""Tenant (a gym business) and its branches."""

import uuid
from enum import StrEnum

from sqlalchemy import CheckConstraint, ForeignKey, SmallInteger, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.mixins import ContactAddressMixin


class TenantStatus(StrEnum):
    PENDING = "pending"
    ACTIVE = "active"
    SUSPENDED = "suspended"
    DEACTIVATED = "deactivated"


class BranchStatus(StrEnum):
    ACTIVE = "active"
    INACTIVE = "inactive"


def _one_of(column: str, values: type[StrEnum]) -> str:
    allowed = ", ".join(f"'{value}'" for value in values)
    return f"{column} IN ({allowed})"


class Tenant(UUIDPrimaryKeyMixin, TimestampMixin, ContactAddressMixin, Base):
    __tablename__ = "tenants"
    __table_args__ = (
        UniqueConstraint("slug"),
        CheckConstraint("btrim(name) <> ''", name="name_not_blank"),
        CheckConstraint("slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'", name="slug_format"),
        CheckConstraint(_one_of("status", TenantStatus), name="status_valid"),
        CheckConstraint("week_starts_on BETWEEN 0 AND 6", name="week_start_valid"),
    )

    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(63))
    status: Mapped[str] = mapped_column(String(20), server_default=TenantStatus.PENDING)
    legal_name: Mapped[str | None] = mapped_column(String(200))
    website: Mapped[str | None] = mapped_column(String(200))
    tax_id: Mapped[str | None] = mapped_column(String(50))
    timezone: Mapped[str] = mapped_column(String(64), server_default="UTC")
    currency: Mapped[str] = mapped_column(String(3), server_default="USD")
    locale: Mapped[str] = mapped_column(String(10), server_default="en-US")
    week_starts_on: Mapped[int] = mapped_column(SmallInteger, server_default="0")  # 0 = Monday

    # passive_deletes="all": never null out tenant_id; let the database refuse the delete.
    branches: Mapped[list["Branch"]] = relationship(back_populates="tenant", passive_deletes="all")


class Branch(UUIDPrimaryKeyMixin, TimestampMixin, ContactAddressMixin, Base):
    __tablename__ = "branches"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code"),
        # Target for composite foreign keys: branch-scoped tables reference (tenant_id, branch_id),
        # which makes a cross-tenant reference impossible at the database level.
        UniqueConstraint("tenant_id", "id"),
        CheckConstraint("btrim(name) <> ''", name="name_not_blank"),
        CheckConstraint("code ~ '^[A-Z0-9][A-Z0-9_-]*$'", name="code_format"),
        CheckConstraint(_one_of("status", BranchStatus), name="status_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="RESTRICT"))
    name: Mapped[str] = mapped_column(String(200))
    code: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), server_default=BranchStatus.ACTIVE)
    timezone: Mapped[str | None] = mapped_column(String(64))  # None: same as the gym
    has_own_hours: Mapped[bool] = mapped_column(server_default="false")

    tenant: Mapped[Tenant] = relationship(back_populates="branches")
