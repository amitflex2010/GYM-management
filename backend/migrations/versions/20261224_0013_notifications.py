"""Member reminders: per-gym settings, opt-outs, messages and scheduler runs

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _column(name: str, kind, nullable: bool = False, **more) -> sa.Column:
    return sa.Column(name, kind, nullable=nullable, **more)


def _moment(name: str, **more) -> sa.Column:
    return _column(name, sa.DateTime(timezone=True), **more)


def _timestamps() -> list:
    return [
        _moment("created_at", server_default=sa.func.now()),
        _moment("updated_at", server_default=sa.func.now()),
    ]


def _id(table: str) -> list:
    return [
        _column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()")),
        sa.PrimaryKeyConstraint("id", name=f"pk_{table}"),
    ]


def _member_fk(table: str, ondelete: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["tenant_id", "member_id"],
        ["members.tenant_id", "members.id"],
        name=op.f(f"fk_{table}_tenant_id_member_id_members"),
        ondelete=ondelete,
    )


def upgrade() -> None:
    table = "notification_settings"
    op.create_table(
        table,
        _column("tenant_id", sa.Uuid()),
        *_timestamps(),
        _column("membership_expiry", sa.Boolean()),
        _column("expiry_days", postgresql.ARRAY(sa.SmallInteger())),
        _column("payment_due", sa.Boolean()),
        _column("payment_grace_days", sa.SmallInteger()),
        _column("payment_repeat_days", sa.SmallInteger()),
        _column("class_updates", sa.Boolean()),
        sa.PrimaryKeyConstraint("tenant_id", name=f"pk_{table}"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f(f"fk_{table}_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("payment_grace_days BETWEEN 0 AND 90", name="grace_valid"),
        sa.CheckConstraint("payment_repeat_days BETWEEN 1 AND 90", name="repeat_valid"),
    )

    table = "notification_opt_outs"
    op.create_table(
        table,
        _column("tenant_id", sa.Uuid()),
        _column("member_id", sa.Uuid()),
        sa.PrimaryKeyConstraint("tenant_id", "member_id", name=f"pk_{table}"),
        _member_fk(table, "CASCADE"),
    )

    table = "notifications"
    op.create_table(
        table,
        *_id(table),
        *_timestamps(),
        _column("tenant_id", sa.Uuid()),
        _column("member_id", sa.Uuid()),
        _column("kind", sa.String(30)),
        _column("dedupe_key", sa.String(120)),
        _column("channel", sa.String(10), server_default="email"),
        _column("subject", sa.String(200)),
        _column("status", sa.String(10), server_default="pending"),
        _column("attempts", sa.SmallInteger(), server_default="0"),
        _moment("next_attempt_at"),
        _column("error_code", sa.String(60), nullable=True),
        _moment("sent_at", nullable=True),
        _member_fk(table, "RESTRICT"),
        sa.UniqueConstraint("tenant_id", "dedupe_key", name=f"uq_{table}_tenant_id_dedupe_key"),
        sa.CheckConstraint(
            "status IN ('pending', 'sending', 'sent', 'failed', 'cancelled')", name="status_valid"
        ),
    )
    op.create_index("ix_notifications_tenant_id_created_at", table, ["tenant_id", "created_at"])
    op.create_index(
        "ix_notifications_waiting",
        table,
        ["tenant_id", "kind", "next_attempt_at"],
        postgresql_where=sa.text("status = 'pending'"),
    )

    table = "automation_runs"
    op.create_table(
        table,
        *_id(table),
        _column("kind", sa.String(30)),
        _moment("started_at"),
        _column("queued", sa.Integer(), server_default="0"),
        _column("sent", sa.Integer(), server_default="0"),
        _column("failed", sa.Integer(), server_default="0"),
        _column("cancelled", sa.Integer(), server_default="0"),
    )
    op.create_index("ix_automation_runs_kind_started_at", table, ["kind", "started_at"])


def downgrade() -> None:
    for table in (
        "automation_runs",
        "notifications",
        "notification_opt_outs",
        "notification_settings",
    ):
        op.drop_table(table)
