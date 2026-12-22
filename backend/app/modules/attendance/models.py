"""Visits. A visit is never deleted: a mistaken check-in is cancelled, with a reason."""

import datetime as dt
import uuid
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Source(StrEnum):
    """How the member was identified (ADR 7). NFC is the member's own phone at a gate tag."""

    STAFF = "staff"
    NFC = "nfc"
    QR = "qr"
    RFID = "rfid"
    TURNSTILE = "turnstile"


class Visit(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "visits"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "member_id"], ["members.tenant_id", "members.id"], ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "branch_id"], ["branches.tenant_id", "branches.id"], ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "subscription_id"],
            ["subscriptions.tenant_id", "subscriptions.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("source IN ('staff', 'qr', 'rfid', 'turnstile')", name="source_valid"),
        CheckConstraint("checked_out_at >= checked_in_at", name="times_valid"),
        CheckConstraint("(cancelled_at IS NULL) = (cancel_reason IS NULL)", name="cancel_complete"),
        Index("ix_visits_tenant_id_visit_date", "tenant_id", "visit_date"),
        Index("ix_visits_member_id_checked_in_at", "member_id", "checked_in_at"),
    )

    tenant_id: Mapped[uuid.UUID]
    member_id: Mapped[uuid.UUID]
    branch_id: Mapped[uuid.UUID]
    subscription_id: Mapped[uuid.UUID | None]  # what let them in; empty if admitted without
    visit_date: Mapped[dt.date]  # in the branch's time zone
    checked_in_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    checked_out_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    source: Mapped[str] = mapped_column(String(20))
    # Empty for a device, which is not a user.
    checked_in_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT")
    )
    checked_in_by_name: Mapped[str] = mapped_column(String(200))
    override_reason: Mapped[str | None] = mapped_column(String(500))
    cancelled_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_reason: Mapped[str | None] = mapped_column(String(500))
