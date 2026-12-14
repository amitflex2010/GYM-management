"""Create users, sessions, memberships, role assignments and account tokens

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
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


def _timestamp(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("full_name", sa.String(200), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=True),
        sa.Column("is_platform_admin", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("status", sa.String(20), server_default="active", nullable=False),
        sa.Column("failed_login_count", sa.Integer(), server_default="0", nullable=False),
        _timestamp("locked_until", nullable=True),
        *_id_and_timestamps(),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("email", name="uq_users_email"),
        sa.CheckConstraint("email = lower(email)", name=op.f("ck_users_email_lowercase")),
        sa.CheckConstraint("status IN ('active', 'inactive')", name=op.f("ck_users_status_valid")),
    )
    op.create_table(
        "user_sessions",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        _timestamp("expires_at"),
        _timestamp("last_seen_at"),
        _timestamp("revoked_at", nullable=True),
        *_id_and_timestamps(),
        sa.PrimaryKeyConstraint("id", name="pk_user_sessions"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_user_sessions_user_id_users",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("token_hash", name="uq_user_sessions_token_hash"),
    )
    op.create_index("ix_user_sessions_user_id", "user_sessions", ["user_id"])
    op.create_table(
        "tenant_memberships",
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("full_name", sa.String(200), nullable=False),
        sa.Column("status", sa.String(20), server_default="invited", nullable=False),
        _timestamp("accepted_at", nullable=True),
        *_id_and_timestamps(),
        sa.PrimaryKeyConstraint("id", name="pk_tenant_memberships"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_tenant_memberships_tenant_id_tenants",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_tenant_memberships_user_id_users",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("tenant_id", "user_id", name="uq_tenant_memberships_tenant_id_user_id"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_tenant_memberships_tenant_id_id"),
        sa.CheckConstraint(
            "status IN ('invited', 'active', 'inactive')",
            name=op.f("ck_tenant_memberships_status_valid"),
        ),
    )
    op.create_index("ix_tenant_memberships_user_id", "tenant_memberships", ["user_id"])
    op.create_table(
        "role_assignments",
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("membership_id", sa.Uuid(), nullable=False),
        sa.Column("branch_id", sa.Uuid(), nullable=True),
        sa.Column("role", sa.String(20), nullable=False),
        *_id_and_timestamps(),
        sa.PrimaryKeyConstraint("id", name="pk_role_assignments"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "membership_id"],
            ["tenant_memberships.tenant_id", "tenant_memberships.id"],
            name="fk_role_assignments_tenant_id_membership_id_tenant_memberships",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "branch_id"],
            ["branches.tenant_id", "branches.id"],
            name="fk_role_assignments_tenant_id_branch_id_branches",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "membership_id",
            "role",
            "branch_id",
            name="uq_role_assignments_membership_id_role_branch_id",
            postgresql_nulls_not_distinct=True,
        ),
        sa.CheckConstraint(
            "role IN ('gym_owner', 'gym_admin', 'receptionist', 'trainer', 'member')",
            name=op.f("ck_role_assignments_role_valid"),
        ),
        sa.CheckConstraint(
            "role <> 'gym_owner' OR branch_id IS NULL",
            name=op.f("ck_role_assignments_owner_is_gym_wide"),
        ),
    )
    op.create_table(
        "account_tokens",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("membership_id", sa.Uuid(), nullable=True),
        sa.Column("purpose", sa.String(20), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        _timestamp("expires_at"),
        _timestamp("used_at", nullable=True),
        *_id_and_timestamps(),
        sa.PrimaryKeyConstraint("id", name="pk_account_tokens"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_account_tokens_user_id_users",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["membership_id"],
            ["tenant_memberships.id"],
            name="fk_account_tokens_membership_id_tenant_memberships",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("token_hash", name="uq_account_tokens_token_hash"),
        sa.CheckConstraint(
            "purpose IN ('invitation', 'password_reset')",
            name=op.f("ck_account_tokens_purpose_valid"),
        ),
        sa.CheckConstraint(
            "(purpose = 'invitation') = (membership_id IS NOT NULL)",
            name=op.f("ck_account_tokens_membership_matches"),
        ),
    )
    op.create_index("ix_account_tokens_user_id", "account_tokens", ["user_id"])
    op.create_index("ix_account_tokens_membership_id", "account_tokens", ["membership_id"])


def downgrade() -> None:
    op.drop_table("account_tokens")
    op.drop_table("role_assignments")
    op.drop_table("tenant_memberships")
    op.drop_table("user_sessions")
    op.drop_table("users")
