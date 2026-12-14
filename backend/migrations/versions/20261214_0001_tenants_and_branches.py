"""Create tenants and branches

Revision ID: 0001
Revises:
Create Date: 2026-12-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _id_and_timestamps() -> list[sa.Column]:
    return [
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    ]


def upgrade() -> None:
    op.create_table(
        "tenants",
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("slug", sa.String(63), nullable=False),
        sa.Column("status", sa.String(20), server_default="pending", nullable=False),
        *_id_and_timestamps(),
        sa.PrimaryKeyConstraint("id", name="pk_tenants"),
        sa.UniqueConstraint("slug", name="uq_tenants_slug"),
        sa.CheckConstraint("btrim(name) <> ''", name=op.f("ck_tenants_name_not_blank")),
        sa.CheckConstraint(
            "slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'", name=op.f("ck_tenants_slug_format")
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'active', 'suspended', 'deactivated')",
            name=op.f("ck_tenants_status_valid"),
        ),
    )
    op.create_table(
        "branches",
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("code", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), server_default="active", nullable=False),
        *_id_and_timestamps(),
        sa.PrimaryKeyConstraint("id", name="pk_branches"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_branches_tenant_id_tenants",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("tenant_id", "code", name="uq_branches_tenant_id_code"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_branches_tenant_id_id"),
        sa.CheckConstraint("btrim(name) <> ''", name=op.f("ck_branches_name_not_blank")),
        sa.CheckConstraint("code ~ '^[A-Z0-9][A-Z0-9_-]*$'", name=op.f("ck_branches_code_format")),
        sa.CheckConstraint(
            "status IN ('active', 'inactive')", name=op.f("ck_branches_status_valid")
        ),
    )


def downgrade() -> None:
    op.drop_table("branches")
    op.drop_table("tenants")
