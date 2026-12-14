"""Exercise library, workout plans, assignments, workout records and measurements

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MEASURES = (
    "weight_kg",
    "body_fat_percent",
    "waist_cm",
    "chest_cm",
    "hips_cm",
    "arm_cm",
    "thigh_cm",
)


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
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f(f"fk_{table}_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
    ]


def _voidable() -> list:
    return [
        _column("recorded_by_name", sa.String(200)),
        _moment("cancelled_at", nullable=True),
        _optional("cancelled_by_name", sa.String(200)),
        _optional("cancel_reason", sa.String(500)),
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


def _unique_id(table: str) -> sa.UniqueConstraint:
    return sa.UniqueConstraint("tenant_id", "id", name=f"uq_{table}_tenant_id_id")


def _unique_name(table: str) -> None:
    op.create_index(
        f"uq_{table}_tenant_id_name", table, ["tenant_id", sa.text("lower(name)")], unique=True
    )


def upgrade() -> None:
    table = "exercises"
    op.create_table(
        table,
        *_base(table),
        _column("name", sa.String(100)),
        _optional("category_id", sa.Uuid()),
        _optional("instructions", sa.String(4000)),
        _optional("media_url", sa.String(200)),
        _column("created_by_id", sa.Uuid()),
        _column("is_active", sa.Boolean(), server_default="true"),
        _same_tenant(table, "category_id", "lookup_values"),
        _same_tenant(table, "created_by_id", "tenant_memberships"),
        _unique_id(table),
    )
    _unique_name(table)

    table = "workout_plans"
    op.create_table(
        table,
        *_base(table),
        _column("name", sa.String(100)),
        _optional("goal", sa.String(1000)),
        _column("created_by_id", sa.Uuid()),
        _column("is_active", sa.Boolean(), server_default="true"),
        _same_tenant(table, "created_by_id", "tenant_memberships"),
        _unique_id(table),
    )
    _unique_name(table)

    table = "workout_plan_versions"
    op.create_table(
        table,
        *_base(table),
        _column("plan_id", sa.Uuid()),
        _column("number", sa.Integer()),
        _column("days", postgresql.JSONB()),
        _column("created_by_name", sa.String(200)),
        _same_tenant(table, "plan_id", "workout_plans"),
        _unique_id(table),
        sa.UniqueConstraint("plan_id", "number", name=f"uq_{table}_plan_id_number"),
    )

    table = "workout_assignments"
    op.create_table(
        table,
        *_base(table),
        _column("member_id", sa.Uuid()),
        _column("version_id", sa.Uuid()),
        _moment("started_at"),
        _column("assigned_by_name", sa.String(200)),
        _moment("ended_at", nullable=True),
        _optional("ended_by_name", sa.String(200)),
        _optional("end_reason", sa.String(500)),
        _same_tenant(table, "member_id", "members"),
        _same_tenant(table, "version_id", "workout_plan_versions"),
        _unique_id(table),
        _check(table, "period_valid", "ended_at >= started_at"),
    )
    op.create_index(
        "uq_workout_assignments_current",
        table,
        ["member_id"],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL"),
    )
    op.create_index("ix_workout_assignments_member_id", table, ["member_id"])

    table = "workout_logs"
    op.create_table(
        table,
        *_base(table),
        _column("member_id", sa.Uuid()),
        _column("assignment_id", sa.Uuid()),
        _column("day_number", sa.SmallInteger()),
        _column("day_name", sa.String(100)),
        _column("performed_on", sa.Date()),
        _column("exercises_done", sa.SmallInteger()),
        _column("exercises_total", sa.SmallInteger()),
        _column("skipped", postgresql.JSONB()),
        _optional("effort", sa.SmallInteger()),
        _optional("feedback", sa.String(1000)),
        *_voidable(),
        _same_tenant(table, "member_id", "members"),
        _same_tenant(table, "assignment_id", "workout_assignments"),
        _check(table, "done_within_total", "exercises_done BETWEEN 0 AND exercises_total"),
        _check(table, "effort_valid", "effort BETWEEN 1 AND 5"),
    )
    op.create_index(
        "uq_workout_logs_once",
        table,
        ["assignment_id", "performed_on", "day_number"],
        unique=True,
        postgresql_where=sa.text("cancelled_at IS NULL"),
    )
    op.create_index("ix_workout_logs_member_id_performed_on", table, ["member_id", "performed_on"])

    table = "body_measurements"
    op.create_table(
        table,
        *_base(table),
        _column("member_id", sa.Uuid()),
        _column("measured_on", sa.Date()),
        *[
            _optional(name, sa.Numeric(4 if name == "body_fat_percent" else 5, 1))
            for name in MEASURES
        ],
        _optional("notes", sa.String(500)),
        *_voidable(),
        _same_tenant(table, "member_id", "members"),
        _check(table, "something_measured", f"num_nonnulls({', '.join(MEASURES)}) > 0"),
    )
    op.create_index(
        "ix_body_measurements_member_id_measured_on", table, ["member_id", "measured_on"]
    )


def downgrade() -> None:
    for table in (
        "body_measurements",
        "workout_logs",
        "workout_assignments",
        "workout_plan_versions",
        "workout_plans",
        "exercises",
    ):
        op.drop_table(table)
