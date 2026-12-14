"""Class types, sessions, bookings and booking rules

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-20
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _column(name: str, kind, nullable: bool = False, **more) -> sa.Column:
    return sa.Column(name, kind, nullable=nullable, **more)


def _optional(name: str, kind) -> sa.Column:
    return _column(name, kind, nullable=True)


def _moment(name: str, **more) -> sa.Column:
    return _column(name, sa.DateTime(timezone=True), **more)


def _stamps() -> list:
    return [
        _moment("created_at", server_default=sa.func.now()),
        _moment("updated_at", server_default=sa.func.now()),
    ]


def _base(table: str) -> list:
    return [
        _column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()")),
        _column("tenant_id", sa.Uuid()),
        *_stamps(),
        sa.PrimaryKeyConstraint("id", name=f"pk_{table}"),
    ]


def _tenant_fk(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["tenant_id"],
        ["tenants.id"],
        name=op.f(f"fk_{table}_tenant_id_tenants"),
        ondelete="RESTRICT",
    )


def _same_tenant(table: str, column: str, target: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["tenant_id", column],
        [f"{target}.tenant_id", f"{target}.id"],
        name=op.f(f"fk_{table}_tenant_id_{column}_{target}"),
        ondelete="RESTRICT",
    )


def _check(table: str, name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_{table}_{name}"))


def upgrade() -> None:
    table = "class_settings"
    op.create_table(
        table,
        _column("tenant_id", sa.Uuid()),
        _column("booking_days_ahead", sa.SmallInteger()),
        _column("cancel_cutoff_minutes", sa.Integer()),
        _column("max_upcoming", sa.SmallInteger()),
        _column("max_per_day", sa.SmallInteger()),
        _column("waitlist_size", sa.SmallInteger()),
        *_stamps(),
        sa.PrimaryKeyConstraint("tenant_id", name="pk_class_settings"),
        _tenant_fk(table),
        _check(table, "ahead_valid", "booking_days_ahead BETWEEN 0 AND 366"),
        _check(table, "cutoff_valid", "cancel_cutoff_minutes BETWEEN 0 AND 10080"),
        _check(table, "upcoming_valid", "max_upcoming BETWEEN 1 AND 100"),
        _check(table, "per_day_valid", "max_per_day BETWEEN 1 AND 20"),
        _check(table, "waitlist_valid", "waitlist_size BETWEEN 0 AND 100"),
    )

    table = "class_types"
    op.create_table(
        table,
        *_base(table),
        _column("name", sa.String(100)),
        _optional("category_id", sa.Uuid()),
        _optional("description", sa.String(1000)),
        _column("duration_minutes", sa.SmallInteger()),
        _column("capacity", sa.SmallInteger()),
        _column("is_active", sa.Boolean(), server_default="true"),
        _tenant_fk(table),
        _same_tenant(table, "category_id", "lookup_values"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_class_types_tenant_id_id"),
        _check(table, "duration_valid", "duration_minutes BETWEEN 5 AND 480"),
        _check(table, "capacity_valid", "capacity BETWEEN 1 AND 500"),
    )
    op.create_index(
        "uq_class_types_tenant_id_name", table, ["tenant_id", sa.text("lower(name)")], unique=True
    )

    table = "class_sessions"
    op.create_table(
        table,
        *_base(table),
        _column("class_type_id", sa.Uuid()),
        _column("branch_id", sa.Uuid()),
        _column("trainer_id", sa.Uuid()),
        _optional("room", sa.String(100)),
        _column("date", sa.Date()),
        _column("starts_minute", sa.SmallInteger()),
        _column("ends_minute", sa.SmallInteger()),
        _column("capacity", sa.SmallInteger()),
        _optional("series_id", sa.Uuid()),
        _column("status", sa.String(20), server_default="scheduled"),
        _optional("cancel_reason", sa.String(500)),
        _same_tenant(table, "class_type_id", "class_types"),
        _same_tenant(table, "branch_id", "branches"),
        _same_tenant(table, "trainer_id", "tenant_memberships"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_class_sessions_tenant_id_id"),
        _check(
            table,
            "times_valid",
            "starts_minute >= 0 AND ends_minute <= 1440 AND starts_minute < ends_minute",
        ),
        _check(table, "capacity_valid", "capacity BETWEEN 1 AND 500"),
        _check(table, "status_valid", "status IN ('scheduled', 'cancelled')"),
    )
    op.create_index("ix_class_sessions_branch_id_date", table, ["branch_id", "date"])
    op.create_index("ix_class_sessions_trainer_id_date", table, ["trainer_id", "date"])
    during = "date WITH =, int4range(starts_minute, ends_minute) WITH &&"
    op.execute(
        "ALTER TABLE class_sessions ADD CONSTRAINT ex_class_sessions_trainer EXCLUDE USING gist "
        f"(trainer_id WITH =, {during}) WHERE (status = 'scheduled')"
    )
    op.execute(
        "ALTER TABLE class_sessions ADD CONSTRAINT ex_class_sessions_room EXCLUDE USING gist "
        f"(branch_id WITH =, lower(room) WITH =, {during}) "
        "WHERE (status = 'scheduled' AND room IS NOT NULL)"
    )

    table = "class_bookings"
    op.create_table(
        table,
        *_base(table),
        _column("session_id", sa.Uuid()),
        _column("member_id", sa.Uuid()),
        _column("status", sa.String(20)),
        _moment("queued_at"),
        _column("booked_by_name", sa.String(200)),
        _moment("promoted_at", nullable=True),
        _moment("cancelled_at", nullable=True),
        _optional("cancelled_by_name", sa.String(200)),
        _optional("cancel_reason", sa.String(500)),
        _column("late_cancel", sa.Boolean(), server_default="false"),
        _moment("marked_at", nullable=True),
        _optional("marked_by_name", sa.String(200)),
        _same_tenant(table, "session_id", "class_sessions"),
        _same_tenant(table, "member_id", "members"),
        _check(
            table,
            "status_valid",
            "status IN ('booked', 'waitlisted', 'attended', 'no_show', 'cancelled')",
        ),
    )
    op.create_index(
        "uq_class_bookings_live",
        table,
        ["session_id", "member_id"],
        unique=True,
        postgresql_where=sa.text("status <> 'cancelled'"),
    )
    op.create_index("ix_class_bookings_member_id", table, ["member_id"])
    op.create_index("ix_class_bookings_session_id", table, ["session_id"])


def downgrade() -> None:
    op.drop_table("class_bookings")
    op.drop_table("class_sessions")
    op.drop_table("class_types")
    op.drop_table("class_settings")
