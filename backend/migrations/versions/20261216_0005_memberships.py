"""Membership plans, subscriptions and freezes

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-16
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _id() -> sa.Column:
    return sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False)


def _moment(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def _column(name: str, kind, nullable: bool = False, **more) -> sa.Column:
    return sa.Column(name, kind, nullable=nullable, **more)


def _terms() -> list[sa.Column]:
    return [
        _column("duration_value", sa.Integer()),
        _column("duration_unit", sa.String(10)),
        _column("benefits", postgresql.ARRAY(sa.String(200)), server_default=sa.text("'{}'")),
        _column("branch_ids", postgresql.ARRAY(sa.Uuid()), server_default=sa.text("'{}'")),
        _column("freeze_days_allowed", sa.Integer(), server_default="0"),
    ]


def _check(table: str, name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_{table}_{name}"))


def _fk(table: str, columns: list[str], target: str, targets: list[str]) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        columns,
        [f"{target}.{column}" for column in targets],
        name=op.f(f"fk_{table}_{'_'.join(columns)}_{target}"),
        ondelete="RESTRICT",
    )


def upgrade() -> None:
    # Lets an exclusion constraint compare ids alongside date ranges.
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    op.add_column("member_events", _column("detail", sa.String(200), nullable=True))

    plans = "membership_plans"
    op.create_table(
        plans,
        _id(),
        _column("tenant_id", sa.Uuid()),
        _column("name", sa.String(100)),
        _column("description", sa.String(1000), nullable=True),
        _column("price", sa.Numeric(12, 2)),
        _column("is_active", sa.Boolean(), server_default="true"),
        *_terms(),
        _moment("created_at"),
        _moment("updated_at"),
        sa.PrimaryKeyConstraint("id", name="pk_membership_plans"),
        _fk(plans, ["tenant_id"], "tenants", ["id"]),
        sa.UniqueConstraint("tenant_id", "id", name="uq_membership_plans_tenant_id_id"),
        _check(plans, "unit_valid", "duration_unit IN ('days', 'months')"),
        _check(plans, "duration_positive", "duration_value > 0"),
        _check(plans, "price_not_negative", "price >= 0"),
        _check(plans, "freeze_not_negative", "freeze_days_allowed >= 0"),
    )
    op.create_index(
        "uq_membership_plans_tenant_id_name",
        plans,
        ["tenant_id", sa.text("lower(name)")],
        unique=True,
    )

    subs = "subscriptions"
    op.create_table(
        subs,
        _id(),
        _column("tenant_id", sa.Uuid()),
        _column("member_id", sa.Uuid()),
        _column("plan_id", sa.Uuid()),
        _column("previous_id", sa.Uuid(), nullable=True),
        _column("kind", sa.String(10)),
        _column("plan_name", sa.String(100)),
        _column("list_price", sa.Numeric(12, 2)),
        _column("price", sa.Numeric(12, 2)),
        _column("currency", sa.String(3)),
        _column("start_date", sa.Date()),
        _column("end_date", sa.Date()),
        _column("sold_end_date", sa.Date()),
        _column("suspended_on", sa.Date(), nullable=True),
        _column("ended_on", sa.Date(), nullable=True),
        _column("ended_as", sa.String(10), nullable=True),
        *_terms(),
        _moment("created_at"),
        _moment("updated_at"),
        sa.PrimaryKeyConstraint("id", name="pk_subscriptions"),
        _fk(subs, ["tenant_id", "member_id"], "members", ["tenant_id", "id"]),
        _fk(subs, ["tenant_id", "plan_id"], "membership_plans", ["tenant_id", "id"]),
        _fk(subs, ["previous_id"], "subscriptions", ["id"]),
        sa.UniqueConstraint("tenant_id", "id", name="uq_subscriptions_tenant_id_id"),
        _check(subs, "period_valid", "end_date >= start_date"),
        _check(subs, "kind_valid", "kind IN ('new', 'renewal', 'change')"),
        _check(subs, "ending_complete", "(ended_on IS NULL) = (ended_as IS NULL)"),
        _check(subs, "ended_as_valid", "ended_as IN ('cancelled', 'changed')"),
        _check(subs, "price_not_negative", "price >= 0"),
    )
    op.create_index("ix_subscriptions_member_id", subs, ["member_id"])
    op.create_index("ix_subscriptions_tenant_id_end_date", subs, ["tenant_id", "end_date"])
    # Deferred: moving a queued renewal along is checked once everything has moved.
    op.execute(
        """
        ALTER TABLE subscriptions ADD CONSTRAINT ex_subscriptions_no_overlap
        EXCLUDE USING gist (member_id WITH =, daterange(start_date, end_date, '[]') WITH &&)
        WHERE (ended_as IS NULL)
        DEFERRABLE INITIALLY DEFERRED
        """
    )

    freezes = "subscription_freezes"
    op.create_table(
        freezes,
        _id(),
        _column("tenant_id", sa.Uuid()),
        _column("subscription_id", sa.Uuid()),
        _column("start_date", sa.Date()),
        _column("end_date", sa.Date()),
        _column("reason", sa.String(500), nullable=True),
        _column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id", name="pk_subscription_freezes"),
        _fk(freezes, ["tenant_id", "subscription_id"], "subscriptions", ["tenant_id", "id"]),
        _check(freezes, "period_valid", "end_date >= start_date"),
    )
    op.create_index("ix_subscription_freezes_subscription_id", freezes, ["subscription_id"])


def downgrade() -> None:
    for table in ("subscription_freezes", "subscriptions", "membership_plans"):
        op.drop_table(table)
    op.drop_column("member_events", "detail")
