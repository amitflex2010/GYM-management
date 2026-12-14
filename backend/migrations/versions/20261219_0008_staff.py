"""Staff profiles, shifts and trainer assignments

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _column(name: str, kind, nullable: bool = False, **more) -> sa.Column:
    return sa.Column(name, kind, nullable=nullable, **more)


def _optional(name: str, kind) -> sa.Column:
    return _column(name, kind, nullable=True)


def _moment(name: str, **more) -> sa.Column:
    return _column(name, sa.DateTime(timezone=True), **more)


def _base(table: str) -> list:
    return [
        _column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()")),
        _column("tenant_id", sa.Uuid()),
        _moment("created_at", server_default=sa.func.now()),
        _moment("updated_at", server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id", name=f"pk_{table}"),
    ]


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
    table = "staff_profiles"
    op.create_table(
        table,
        *_base(table),
        _column("membership_id", sa.Uuid()),
        _optional("phone", sa.String(30)),
        _optional("job_title", sa.String(100)),
        _optional("engagement", sa.String(20)),
        _column("engagement_status", sa.String(20), server_default="active"),
        _optional("started_on", sa.Date()),
        _optional("ended_on", sa.Date()),
        _optional("notes", sa.String(2000)),
        _optional("bio", sa.String(2000)),
        _column("skills", postgresql.ARRAY(sa.String(100)), server_default=sa.text("'{}'")),
        _column("specialization_ids", postgresql.ARRAY(sa.Uuid()), server_default=sa.text("'{}'")),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_staff_profiles_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        _same_tenant(table, "membership_id", "tenant_memberships"),
        sa.UniqueConstraint("membership_id", name="uq_staff_profiles_membership_id"),
        _check(table, "engagement_valid", "engagement IN ('employee', 'contractor', 'volunteer')"),
        _check(table, "status_valid", "engagement_status IN ('active', 'on_leave', 'ended')"),
        _check(table, "dates_valid", "ended_on >= started_on"),
    )

    table = "staff_shifts"
    op.create_table(
        table,
        *_base(table),
        _column("membership_id", sa.Uuid()),
        _column("branch_id", sa.Uuid()),
        _column("weekday", sa.SmallInteger()),
        _column("starts_minute", sa.SmallInteger()),
        _column("ends_minute", sa.SmallInteger()),
        _same_tenant(table, "membership_id", "tenant_memberships"),
        _same_tenant(table, "branch_id", "branches"),
        _check(table, "weekday_valid", "weekday BETWEEN 0 AND 6"),
        _check(
            table,
            "times_valid",
            "starts_minute >= 0 AND ends_minute <= 1440 AND starts_minute < ends_minute",
        ),
    )
    op.create_index("ix_staff_shifts_tenant_id_branch_id", table, ["tenant_id", "branch_id"])
    # One person cannot be in two shifts at once. btree_gist was added for subscriptions.
    op.execute(
        "ALTER TABLE staff_shifts ADD CONSTRAINT ex_staff_shifts_no_overlap EXCLUDE USING gist "
        "(membership_id WITH =, weekday WITH =, int4range(starts_minute, ends_minute) WITH &&)"
    )

    table = "trainer_assignments"
    op.create_table(
        table,
        *_base(table),
        _column("member_id", sa.Uuid()),
        _column("trainer_id", sa.Uuid()),
        _moment("started_at"),
        _column("assigned_by_name", sa.String(200)),
        _moment("ended_at", nullable=True),
        _optional("ended_by_name", sa.String(200)),
        _optional("end_reason", sa.String(500)),
        _same_tenant(table, "trainer_id", "tenant_memberships"),
        _same_tenant(table, "member_id", "members"),
        _check(table, "period_valid", "ended_at >= started_at"),
    )
    op.create_index(
        "uq_trainer_assignments_current",
        table,
        ["member_id"],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL"),
    )
    op.create_index("ix_trainer_assignments_trainer_id", table, ["trainer_id"])
    op.create_index("ix_trainer_assignments_member_id", table, ["member_id"])


def downgrade() -> None:
    op.drop_table("trainer_assignments")
    op.drop_table("staff_shifts")
    op.drop_table("staff_profiles")
