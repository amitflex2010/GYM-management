"""Member visits

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _column(name: str, kind, nullable: bool = False, **more) -> sa.Column:
    return sa.Column(name, kind, nullable=nullable, **more)


def _moment(name: str, **more) -> sa.Column:
    return _column(name, sa.DateTime(timezone=True), **more)


def _same_tenant(column: str, target: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["tenant_id", column],
        [f"{target}.tenant_id", f"{target}.id"],
        name=op.f(f"fk_visits_tenant_id_{column}_{target}"),
        ondelete="RESTRICT",
    )


def _check(name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_visits_{name}"))


def upgrade() -> None:
    op.create_table(
        "visits",
        _column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()")),
        _column("tenant_id", sa.Uuid()),
        _column("member_id", sa.Uuid()),
        _column("branch_id", sa.Uuid()),
        _column("subscription_id", sa.Uuid(), nullable=True),
        _column("visit_date", sa.Date()),
        _moment("checked_in_at"),
        _moment("checked_out_at", nullable=True),
        _column("source", sa.String(20)),
        _column("checked_in_by", sa.Uuid(), nullable=True),
        _column("checked_in_by_name", sa.String(200)),
        _column("override_reason", sa.String(500), nullable=True),
        _moment("cancelled_at", nullable=True),
        _column("cancel_reason", sa.String(500), nullable=True),
        _moment("created_at", server_default=sa.func.now()),
        _moment("updated_at", server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id", name="pk_visits"),
        _same_tenant("member_id", "members"),
        _same_tenant("branch_id", "branches"),
        _same_tenant("subscription_id", "subscriptions"),
        sa.ForeignKeyConstraint(
            ["checked_in_by"],
            ["users.id"],
            name=op.f("fk_visits_checked_in_by_users"),
            ondelete="RESTRICT",
        ),
        _check("source_valid", "source IN ('staff', 'qr', 'rfid', 'turnstile')"),
        _check("times_valid", "checked_out_at >= checked_in_at"),
        _check("cancel_complete", "(cancelled_at IS NULL) = (cancel_reason IS NULL)"),
    )
    op.create_index("ix_visits_tenant_id_visit_date", "visits", ["tenant_id", "visit_date"])
    op.create_index("ix_visits_member_id_checked_in_at", "visits", ["member_id", "checked_in_at"])


def downgrade() -> None:
    op.drop_table("visits")
