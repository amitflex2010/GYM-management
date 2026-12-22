"""Gate tags (NFC stickers at a door) and the sign-ins of members' phones."""

import datetime as dt
import uuid

from sqlalchemy import DateTime, ForeignKey, ForeignKeyConstraint, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class GateTag(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """What a tag says is only a random code; this row says which gym and branch it opens.
    Only the code's hash is kept, so it is shown once, when the tag is made."""

    __tablename__ = "gate_tags"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        UniqueConstraint("code_hash"),
        ForeignKeyConstraint(
            ["tenant_id", "branch_id"], ["branches.tenant_id", "branches.id"], ondelete="RESTRICT"
        ),
        Index("ix_gate_tags_branch_id", "branch_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="RESTRICT"))
    branch_id: Mapped[uuid.UUID]
    name: Mapped[str] = mapped_column(String(100))
    code_hash: Mapped[str] = mapped_column(String(64))
    created_by_name: Mapped[str] = mapped_column(String(200))
    last_used_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    retired_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))


class AppToken(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A member's phone, signed in. Lets it check in and read the member's own basics, nothing
    else. Only the token's hash is kept."""

    __tablename__ = "app_tokens"
    __table_args__ = (UniqueConstraint("token_hash"), Index("ix_app_tokens_user_id", "user_id"))

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    token_hash: Mapped[str] = mapped_column(String(64))
    device_name: Mapped[str] = mapped_column(String(100))
    issued_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
