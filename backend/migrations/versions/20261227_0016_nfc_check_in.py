"""NFC check-in: gate tags, members' phone sign-ins, and a new visit source

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD = "source IN ('staff', 'qr', 'rfid', 'turnstile')"
NEW = "source IN ('staff', 'qr', 'rfid', 'turnstile', 'nfc')"


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    ]


def _id(table: str) -> list:
    return [
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=f"pk_{table}"),
    ]


def upgrade() -> None:
    op.create_table(
        "gate_tags",
        *_id("gate_tags"),
        *_timestamps(),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("branch_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("created_by_name", sa.String(200), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True)),
        sa.Column("retired_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_gate_tags_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "branch_id"],
            ["branches.tenant_id", "branches.id"],
            name=op.f("fk_gate_tags_tenant_id_branch_id_branches"),
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_gate_tags_tenant_id_id"),
        sa.UniqueConstraint("code_hash", name="uq_gate_tags_code_hash"),
    )
    op.create_index("ix_gate_tags_branch_id", "gate_tags", ["branch_id"])
    op.create_table(
        "app_tokens",
        *_id("app_tokens"),
        *_timestamps(),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("device_name", sa.String(100), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_app_tokens_user_id_users"), ondelete="RESTRICT"
        ),
        sa.UniqueConstraint("token_hash", name="uq_app_tokens_token_hash"),
    )
    op.create_index("ix_app_tokens_user_id", "app_tokens", ["user_id"])
    op.drop_constraint("source_valid", "visits", type_="check")
    op.create_check_constraint("source_valid", "visits", NEW)


def downgrade() -> None:
    op.execute("UPDATE visits SET source = 'staff' WHERE source = 'nfc'")
    op.drop_constraint("source_valid", "visits", type_="check")
    op.create_check_constraint("source_valid", "visits", OLD)
    op.drop_table("app_tokens")
    op.drop_table("gate_tags")
