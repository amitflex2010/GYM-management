"""Tenant (a gym business) and its branches."""

import uuid
from enum import StrEnum

from sqlalchemy import CheckConstraint, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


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


class Tenant(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "tenants"
    __table_args__ = (
        UniqueConstraint("slug"),
        CheckConstraint("btrim(name) <> ''", name="name_not_blank"),
        CheckConstraint("slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'", name="slug_format"),
        CheckConstraint(_one_of("status", TenantStatus), name="status_valid"),
    )

    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(63))
    status: Mapped[str] = mapped_column(String(20), server_default=TenantStatus.PENDING)

    # passive_deletes="all": never null out tenant_id; let the database refuse the delete.
    branches: Mapped[list["Branch"]] = relationship(back_populates="tenant", passive_deletes="all")


class Branch(UUIDPrimaryKeyMixin, TimestampMixin, Base):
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

    tenant: Mapped[Tenant] = relationship(back_populates="branches")
