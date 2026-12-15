"""Gym members. A member is a gym's record of a customer, separate from any login account."""

import datetime as dt
import uuid
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    LargeBinary,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class MemberStatus(StrEnum):
    PROSPECT = "prospect"
    ACTIVE = "active"
    INACTIVE = "inactive"
    SUSPENDED = "suspended"
    ARCHIVED = "archived"


class Gender(StrEnum):
    FEMALE = "female"
    MALE = "male"
    OTHER = "other"
    UNDISCLOSED = "undisclosed"


def _member_of_same_tenant() -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["tenant_id", "member_id"], ["members.tenant_id", "members.id"], ondelete="RESTRICT"
    )


class Member(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "members"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "home_branch_id"],
            ["branches.tenant_id", "branches.id"],
            ondelete="RESTRICT",
        ),
        # The sign-in this member uses for the member portal, once they have been invited.
        ForeignKeyConstraint(
            ["tenant_id", "membership_id"],
            ["tenant_memberships.tenant_id", "tenant_memberships.id"],
            ondelete="RESTRICT",
        ),
        UniqueConstraint("tenant_id", "membership_id"),
        UniqueConstraint("tenant_id", "id"),
        UniqueConstraint("tenant_id", "member_number"),
        UniqueConstraint("tenant_id", "phone"),
        UniqueConstraint("tenant_id", "email"),  # NULLs are distinct: email is optional
        CheckConstraint("btrim(full_name) <> ''", name="name_not_blank"),
        CheckConstraint("phone ~ '^\\+?[0-9]{5,20}$'", name="phone_format"),
        CheckConstraint("email = lower(email)", name="email_lowercase"),
        CheckConstraint(
            "status IN ('prospect', 'active', 'inactive', 'suspended', 'archived')",
            name="status_valid",
        ),
        CheckConstraint(
            "gender IN ('female', 'male', 'other', 'undisclosed')", name="gender_valid"
        ),
        Index("ix_members_tenant_id_full_name", "tenant_id", "full_name"),
        Index("ix_members_tenant_id_home_branch_id", "tenant_id", "home_branch_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="RESTRICT"))
    home_branch_id: Mapped[uuid.UUID]
    membership_id: Mapped[uuid.UUID | None]
    member_number: Mapped[int]  # counts up within the gym, never reused
    full_name: Mapped[str] = mapped_column(String(200))
    phone: Mapped[str] = mapped_column(String(21))  # normalised, see members.service
    email: Mapped[str | None] = mapped_column(String(254))
    status: Mapped[str] = mapped_column(String(20))
    joined_on: Mapped[dt.date]
    date_of_birth: Mapped[dt.date | None]
    gender: Mapped[str | None] = mapped_column(String(20))
    address_line1: Mapped[str | None] = mapped_column(String(200))
    address_line2: Mapped[str | None] = mapped_column(String(200))
    city: Mapped[str | None] = mapped_column(String(100))
    state: Mapped[str | None] = mapped_column(String(100))
    postal_code: Mapped[str | None] = mapped_column(String(20))
    emergency_contact_name: Mapped[str | None] = mapped_column(String(200))
    emergency_contact_phone: Mapped[str | None] = mapped_column(String(30))
    emergency_contact_relation: Mapped[str | None] = mapped_column(String(50))
    notes: Mapped[str | None] = mapped_column(String(2000))

    @property
    def code(self) -> str:
        return f"M{self.member_number:06d}"


class MemberEvent(UUIDPrimaryKeyMixin, Base):
    """Append-only history. Records which fields changed, not their values."""

    __tablename__ = "member_events"
    __table_args__ = (
        _member_of_same_tenant(),
        Index("ix_member_events_member_id_occurred_at", "member_id", "occurred_at"),
    )

    tenant_id: Mapped[uuid.UUID]
    member_id: Mapped[uuid.UUID]
    event: Mapped[str] = mapped_column(String(40))
    occurred_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    actor_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    actor_name: Mapped[str] = mapped_column(String(200))  # as this gym knew them at the time
    from_status: Mapped[str | None] = mapped_column(String(20))
    to_status: Mapped[str | None] = mapped_column(String(20))
    reason: Mapped[str | None] = mapped_column(String(500))
    detail: Mapped[str | None] = mapped_column(String(200))  # for example the plan and dates
    changed_fields: Mapped[list[str]] = mapped_column(
        ARRAY(String(40)), server_default=text("'{}'")
    )


class MemberPhoto(Base):
    __tablename__ = "member_photos"
    __table_args__ = (_member_of_same_tenant(),)

    member_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    tenant_id: Mapped[uuid.UUID]
    content_type: Mapped[str] = mapped_column(String(30))
    data: Mapped[bytes] = mapped_column(LargeBinary)
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class MemberDocument(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "member_documents"
    __table_args__ = (
        _member_of_same_tenant(),
        ForeignKeyConstraint(
            ["tenant_id", "document_type_id"],
            ["lookup_values.tenant_id", "lookup_values.id"],
            ondelete="RESTRICT",
        ),
        Index("ix_member_documents_member_id", "member_id"),
    )

    tenant_id: Mapped[uuid.UUID]
    member_id: Mapped[uuid.UUID]
    document_type_id: Mapped[uuid.UUID]
    name: Mapped[str] = mapped_column(String(200))
    content_type: Mapped[str] = mapped_column(String(30))
    size_bytes: Mapped[int]
    data: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)  # not loaded in listings
