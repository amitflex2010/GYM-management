"""Access tokens for AI agents, the audit of their tool calls, and pending confirmations

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _column(name: str, kind, nullable: bool = False, **more) -> sa.Column:
    return sa.Column(name, kind, nullable=nullable, **more)


def _moment(name: str, **more) -> sa.Column:
    return _column(name, sa.DateTime(timezone=True), **more)


def _base(table: str) -> list:
    return [
        _column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()")),
        _column("tenant_id", sa.Uuid()),
        sa.PrimaryKeyConstraint("id", name=f"pk_{table}"),
    ]


def _same_tenant(table: str, column: str, target: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["tenant_id", column],
        [f"{target}.tenant_id", f"{target}.id"],
        name=op.f(f"fk_{table}_tenant_id_{column}_{target}"),
        ondelete="RESTRICT",
    )


def upgrade() -> None:
    op.add_column("users", _moment("credentials_changed_at", nullable=True))

    table = "agent_tokens"
    op.create_table(
        table,
        *_base(table),
        _moment("created_at", server_default=sa.func.now()),
        _moment("updated_at", server_default=sa.func.now()),
        _column("membership_id", sa.Uuid()),
        _column("name", sa.String(100)),
        _column("token_hash", sa.String(64)),
        _column("allow_writes", sa.Boolean(), server_default="false"),
        _moment("expires_at"),
        _moment("issued_at"),
        _moment("last_used_at", nullable=True),
        _moment("revoked_at", nullable=True),
        _column("revoked_by_name", sa.String(200), nullable=True),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f(f"fk_{table}_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        _same_tenant(table, "membership_id", "tenant_memberships"),
        sa.UniqueConstraint("tenant_id", "id", name=f"uq_{table}_tenant_id_id"),
        sa.UniqueConstraint("token_hash", name=f"uq_{table}_token_hash"),
    )
    op.create_index("ix_agent_tokens_membership_id", table, ["membership_id"])

    table = "agent_tool_calls"
    op.create_table(
        table,
        *_base(table),
        _column("token_id", sa.Uuid()),
        _column("actor_name", sa.String(200)),
        _column("tool", sa.String(60)),
        _column("arguments", postgresql.JSONB()),
        _column("outcome", sa.String(20)),
        _column("error_code", sa.String(60), nullable=True),
        _moment("occurred_at"),
        _same_tenant(table, "token_id", "agent_tokens"),
    )
    op.create_index(
        "ix_agent_tool_calls_tenant_id_occurred_at", table, ["tenant_id", "occurred_at"]
    )
    op.create_index("ix_agent_tool_calls_token_id_occurred_at", table, ["token_id", "occurred_at"])

    table = "agent_pending_actions"
    op.create_table(
        table,
        *_base(table),
        _column("token_id", sa.Uuid()),
        _column("code_hash", sa.String(64)),
        _column("tool", sa.String(60)),
        _column("arguments", postgresql.JSONB()),
        _moment("expires_at"),
        _moment("used_at", nullable=True),
        _same_tenant(table, "token_id", "agent_tokens"),
        sa.UniqueConstraint("code_hash", name=f"uq_{table}_code_hash"),
    )
    op.create_index("ix_agent_pending_actions_token_id", table, ["token_id"])


def downgrade() -> None:
    for table in ("agent_pending_actions", "agent_tool_calls", "agent_tokens"):
        op.drop_table(table)
    op.drop_column("users", "credentials_changed_at")
