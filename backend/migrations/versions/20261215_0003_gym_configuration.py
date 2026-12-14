"""Gym profile, branch details and per-gym configuration tables

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-15
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONTACT_COLUMNS = {
    "contact_email": 254,
    "contact_phone": 30,
    "address_line1": 200,
    "address_line2": 200,
    "city": 100,
    "state": 100,
    "postal_code": 20,
    "country_code": 2,
}
TENANT_TEXT_COLUMNS = {"legal_name": 200, "website": 200, "tax_id": 50}
TIMES_VALID = "opens_minute >= 0 AND closes_minute <= 1440 AND opens_minute < closes_minute"

# Frozen copy of the starting values, so this migration never changes meaning.
SEED = {
    "payment_method": ("Cash", "Card", "Bank transfer", "UPI"),
    "class_category": ("Strength", "Cardio", "Yoga", "Dance"),
    "trainer_specialization": ("Strength training", "Weight loss", "Yoga"),
    "exercise_category": ("Strength", "Cardio", "Mobility"),
    "document_type": ("Identity proof", "Medical certificate", "Waiver"),
}


def _text(name: str, length: int) -> sa.Column:
    return sa.Column(name, sa.String(length), nullable=True)


def _tenant_table(name: str, *items) -> None:
    """A tenant-owned table with the usual id, timestamps and tenant foreign key."""
    op.create_table(
        name,
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        *items,
        sa.PrimaryKeyConstraint("id", name=f"pk_{name}"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=f"fk_{name}_tenant_id_tenants",
            ondelete="RESTRICT",
        ),
    )


def _branch_fk(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["tenant_id", "branch_id"],
        ["branches.tenant_id", "branches.id"],
        name=f"fk_{table}_tenant_id_branch_id_branches",
        ondelete="RESTRICT",
    )


def _check(table: str, name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_{table}_{name}"))


def upgrade() -> None:
    for column, length in (CONTACT_COLUMNS | TENANT_TEXT_COLUMNS).items():
        op.add_column("tenants", _text(column, length))
    for column, length, default in (
        ("timezone", 64, "UTC"),
        ("currency", 3, "USD"),
        ("locale", 10, "en-US"),
    ):
        op.add_column(
            "tenants",
            sa.Column(column, sa.String(length), server_default=default, nullable=False),
        )
    op.add_column(
        "tenants",
        sa.Column("week_starts_on", sa.SmallInteger(), server_default="0", nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_tenants_week_start_valid"), "tenants", "week_starts_on BETWEEN 0 AND 6"
    )

    for column, length in CONTACT_COLUMNS.items():
        op.add_column("branches", _text(column, length))
    op.add_column("branches", _text("timezone", 64))
    op.add_column(
        "branches",
        sa.Column("has_own_hours", sa.Boolean(), server_default="false", nullable=False),
    )

    _tenant_table(
        "opening_hours",
        sa.Column("branch_id", sa.Uuid(), nullable=True),
        sa.Column("weekday", sa.SmallInteger(), nullable=False),
        sa.Column("opens_minute", sa.SmallInteger(), nullable=False),
        sa.Column("closes_minute", sa.SmallInteger(), nullable=False),
        _branch_fk("opening_hours"),
        sa.UniqueConstraint(
            "tenant_id",
            "branch_id",
            "weekday",
            "opens_minute",
            name="uq_opening_hours_tenant_id_branch_id_weekday_opens_minute",
            postgresql_nulls_not_distinct=True,
        ),
        _check("opening_hours", "weekday_valid", "weekday BETWEEN 0 AND 6"),
        _check("opening_hours", "times_valid", TIMES_VALID),
    )
    _tenant_table(
        "holidays",
        sa.Column("branch_id", sa.Uuid(), nullable=True),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("opens_minute", sa.SmallInteger(), nullable=True),
        sa.Column("closes_minute", sa.SmallInteger(), nullable=True),
        _branch_fk("holidays"),
        sa.UniqueConstraint(
            "tenant_id",
            "branch_id",
            "date",
            name="uq_holidays_tenant_id_branch_id_date",
            postgresql_nulls_not_distinct=True,
        ),
        _check(
            "holidays",
            "times_valid",
            "(opens_minute IS NULL AND closes_minute IS NULL) OR "
            f"(opens_minute IS NOT NULL AND closes_minute IS NOT NULL AND {TIMES_VALID})",
        ),
    )
    _tenant_table(
        "operating_policies",
        sa.Column("branch_id", sa.Uuid(), nullable=True),
        sa.Column("checkout_required", sa.Boolean(), nullable=True),
        sa.Column("duplicate_checkin_window_minutes", sa.SmallInteger(), nullable=True),
        sa.Column("allow_checkin_outside_hours", sa.Boolean(), nullable=True),
        sa.Column("membership_grace_days", sa.SmallInteger(), nullable=True),
        sa.Column("expiry_reminder_days", sa.SmallInteger(), nullable=True),
        _branch_fk("operating_policies"),
        sa.UniqueConstraint(
            "tenant_id",
            "branch_id",
            name="uq_operating_policies_tenant_id_branch_id",
            postgresql_nulls_not_distinct=True,
        ),
        _check(
            "operating_policies",
            "window_valid",
            "duplicate_checkin_window_minutes BETWEEN 0 AND 1440",
        ),
        _check("operating_policies", "grace_valid", "membership_grace_days BETWEEN 0 AND 90"),
        _check("operating_policies", "reminder_valid", "expiry_reminder_days BETWEEN 0 AND 90"),
        _check(
            "operating_policies",
            "membership_rules_are_gym_wide",
            "branch_id IS NULL OR (membership_grace_days IS NULL AND expiry_reminder_days IS NULL)",
        ),
    )
    _tenant_table(
        "lookup_values",
        sa.Column("category", sa.String(40), nullable=False),
        sa.Column("code", sa.String(40), nullable=False),
        sa.Column("label", sa.String(100), nullable=False),
        sa.Column("sort_order", sa.SmallInteger(), server_default="0", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.UniqueConstraint(
            "tenant_id", "category", "code", name="uq_lookup_values_tenant_id_category_code"
        ),
        _check(
            "lookup_values",
            "category_valid",
            "category IN ('payment_method', 'class_category', 'trainer_specialization', "
            "'exercise_category', 'document_type')",
        ),
        _check("lookup_values", "code_format", "code ~ '^[a-z0-9]+(_[a-z0-9]+)*$'"),
        _check("lookup_values", "label_not_blank", "btrim(label) <> ''"),
    )
    op.create_table(
        "tenant_logos",
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("content_type", sa.String(30), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("tenant_id", name="pk_tenant_logos"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_tenant_logos_tenant_id_tenants",
            ondelete="CASCADE",
        ),
    )

    insert = sa.text(
        "INSERT INTO lookup_values (tenant_id, category, code, label, sort_order) "
        "SELECT id, :category, :code, :label, :position FROM tenants"
    )
    for category, labels in SEED.items():
        for position, label in enumerate(labels):
            op.execute(
                insert.bindparams(
                    category=category,
                    code=label.lower().replace(" ", "_"),
                    label=label,
                    position=position,
                )
            )


def downgrade() -> None:
    for table in (
        "tenant_logos",
        "lookup_values",
        "operating_policies",
        "holidays",
        "opening_hours",
    ):
        op.drop_table(table)
    for column in ["has_own_hours", "timezone", *CONTACT_COLUMNS]:
        op.drop_column("branches", column)
    op.drop_constraint(op.f("ck_tenants_week_start_valid"), "tenants", type_="check")
    for column in [
        "week_starts_on",
        "locale",
        "currency",
        "timezone",
        *TENANT_TEXT_COLUMNS,
        *CONTACT_COLUMNS,
    ]:
        op.drop_column("tenants", column)
