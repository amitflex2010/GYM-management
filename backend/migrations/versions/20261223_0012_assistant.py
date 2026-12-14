"""Assistant conversations; tool calls made by a signed-in person rather than a token

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SHARED = ("agent_tool_calls", "agent_pending_actions")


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


def _membership_fk(table: str) -> str:
    return op.f(f"fk_{table}_tenant_id_membership_id_tenant_memberships")


def upgrade() -> None:
    for table in SHARED:
        op.add_column(table, _column("membership_id", sa.Uuid(), nullable=True))
        op.execute(
            f"UPDATE {table} SET membership_id = t.membership_id "
            f"FROM agent_tokens t WHERE t.id = {table}.token_id"
        )
        op.alter_column(table, "membership_id", nullable=False)
        op.alter_column(table, "token_id", nullable=True)
        op.create_foreign_key(
            _membership_fk(table),
            table,
            "tenant_memberships",
            ["tenant_id", "membership_id"],
            ["tenant_id", "id"],
            ondelete="RESTRICT",
        )
    op.create_index(
        "ix_agent_tool_calls_membership_id_occurred_at",
        "agent_tool_calls",
        ["membership_id", "occurred_at"],
    )

    table = "assistant_conversations"
    op.create_table(
        table,
        *_base(table),
        _moment("created_at", server_default=sa.func.now()),
        _moment("updated_at", server_default=sa.func.now()),
        _column("membership_id", sa.Uuid()),
        _column("title", sa.String(80)),
        _column("pending", postgresql.JSONB(), nullable=True),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f(f"fk_{table}_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "membership_id"],
            ["tenant_memberships.tenant_id", "tenant_memberships.id"],
            name=_membership_fk(table),
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("tenant_id", "id", name=f"uq_{table}_tenant_id_id"),
    )
    op.create_index("ix_assistant_conversations_membership_id", table, ["membership_id"])

    table = "assistant_messages"
    op.create_table(
        table,
        *_base(table),
        _column("conversation_id", sa.Uuid()),
        _column("position", sa.Integer()),
        _column("kind", sa.String(10)),
        _column("data", postgresql.JSONB()),
        _moment("created_at"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "conversation_id"],
            ["assistant_conversations.tenant_id", "assistant_conversations.id"],
            name=op.f(f"fk_{table}_tenant_id_conversation_id_assistant_conversations"),
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "conversation_id", "position", name=f"uq_{table}_conversation_id_position"
        ),
    )


def downgrade() -> None:
    op.drop_table("assistant_messages")
    op.drop_table("assistant_conversations")
    op.drop_index("ix_agent_tool_calls_membership_id_occurred_at", "agent_tool_calls")
    for table in SHARED:
        op.execute(f"DELETE FROM {table} WHERE token_id IS NULL")
        op.drop_constraint(_membership_fk(table), table, type_="foreignkey")
        op.alter_column(table, "token_id", nullable=False)
        op.drop_column(table, "membership_id")
