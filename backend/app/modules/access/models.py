"""Which accounts belong to which gym, and with what roles."""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    String,
    UniqueConstraint,
    false,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.modules.identity.models import User


class MembershipStatus(StrEnum):
    INVITED = "invited"
    ACTIVE = "active"
    INACTIVE = "inactive"


class TenantMembership(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "tenant_memberships"
    __table_args__ = (
        UniqueConstraint("tenant_id", "user_id"),
        UniqueConstraint("tenant_id", "id"),
        CheckConstraint("status IN ('invited', 'active', 'inactive')", name="status_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="RESTRICT"))
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    # The name as this gym knows the person, so one gym never sees what another one typed.
    full_name: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), server_default=MembershipStatus.INVITED)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Off unless an owner turns it on; owners always have it.
    ai_access: Mapped[bool] = mapped_column(Boolean, server_default=false())

    user: Mapped[User] = relationship()
    assignments: Mapped[list["RoleAssignment"]] = relationship(
        cascade="all, delete-orphan", order_by="RoleAssignment.role"
    )


class RoleAssignment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A role held in the whole gym (branch_id NULL) or in a single branch."""

    __tablename__ = "role_assignments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "membership_id"],
            ["tenant_memberships.tenant_id", "tenant_memberships.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "branch_id"],
            ["branches.tenant_id", "branches.id"],
            ondelete="RESTRICT",
        ),
        UniqueConstraint("membership_id", "role", "branch_id", postgresql_nulls_not_distinct=True),
        CheckConstraint(
            "role IN ('gym_owner', 'gym_admin', 'receptionist', 'trainer', 'member')",
            name="role_valid",
        ),
        CheckConstraint("role <> 'gym_owner' OR branch_id IS NULL", name="owner_is_gym_wide"),
    )

    tenant_id: Mapped[uuid.UUID]
    membership_id: Mapped[uuid.UUID]
    branch_id: Mapped[uuid.UUID | None]
    role: Mapped[str] = mapped_column(String(20))
