"""Invoices, payments, credit notes, refunds and billing settings

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-17
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MONEY = sa.Numeric(12, 2)


def _column(name: str, kind, nullable: bool = False, **more) -> sa.Column:
    return sa.Column(name, kind, nullable=nullable, **more)


def _id() -> sa.Column:
    return _column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"))


def _moment(name: str) -> sa.Column:
    return _column(name, sa.DateTime(timezone=True), server_default=sa.func.now())


def _check(table: str, name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_{table}_{name}"))


def _fk(table: str, columns: list[str], target: str, targets: list[str]) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        columns,
        [f"{target}.{column}" for column in targets],
        name=op.f(f"fk_{table}_{'_'.join(columns)}_{target}"),
        ondelete="RESTRICT",
    )


def _same_tenant(table: str, column: str, target: str) -> sa.ForeignKeyConstraint:
    return _fk(table, ["tenant_id", column], target, ["tenant_id", "id"])


def _record(table: str, *items) -> None:
    """A financial record: who made it and when."""
    op.create_table(
        table,
        _id(),
        _column("tenant_id", sa.Uuid()),
        _column("created_by", sa.Uuid()),
        _moment("created_at"),
        sa.PrimaryKeyConstraint("id", name=f"pk_{table}"),
        _fk(table, ["created_by"], "users", ["id"]),
        *items,
    )


def upgrade() -> None:
    op.create_table(
        "billing_settings",
        _column("tenant_id", sa.Uuid()),
        _column("tax_label", sa.String(30)),
        _column("tax_rate", sa.Numeric(5, 2)),
        _column("prices_include_tax", sa.Boolean()),
        _moment("created_at"),
        _moment("updated_at"),
        sa.PrimaryKeyConstraint("tenant_id", name="pk_billing_settings"),
        _fk("billing_settings", ["tenant_id"], "tenants", ["id"]),
        _check("billing_settings", "rate_valid", "tax_rate BETWEEN 0 AND 100"),
    )

    t = "invoices"
    _record(
        t,
        _column("member_id", sa.Uuid()),
        _column("branch_id", sa.Uuid()),
        _column("subscription_id", sa.Uuid(), nullable=True),
        _column("number", sa.Integer()),
        _column("issued_on", sa.Date()),
        _column("currency", sa.String(3)),
        _column("billed_to", sa.String(200)),
        _column("seller_name", sa.String(200)),
        _column("seller_tax_id", sa.String(50), nullable=True),
        _column("subtotal", MONEY),
        _column("discount_total", MONEY),
        _column("tax_label", sa.String(30)),
        _column("tax_rate", sa.Numeric(5, 2)),
        _column("tax_inclusive", sa.Boolean()),
        _column("tax_amount", MONEY),
        _column("total", MONEY),
        _column("voided_on", sa.Date(), nullable=True),
        _column("void_reason", sa.String(500), nullable=True),
        _same_tenant(t, "member_id", "members"),
        _same_tenant(t, "branch_id", "branches"),
        _same_tenant(t, "subscription_id", "subscriptions"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_invoices_tenant_id_id"),
        sa.UniqueConstraint("tenant_id", "number", name="uq_invoices_tenant_id_number"),
        _check(t, "amounts_valid", "total >= 0 AND tax_amount >= 0"),
        _check(t, "void_complete", "(voided_on IS NULL) = (void_reason IS NULL)"),
    )
    op.create_index(
        "uq_invoices_subscription_id",
        t,
        ["subscription_id"],
        unique=True,
        postgresql_where=sa.text("voided_on IS NULL"),
    )
    op.create_index("ix_invoices_member_id", t, ["member_id"])
    op.create_index("ix_invoices_tenant_id_issued_on", t, ["tenant_id", "issued_on"])

    t = "invoice_lines"
    op.create_table(
        t,
        _id(),
        _column("tenant_id", sa.Uuid()),
        _column("invoice_id", sa.Uuid()),
        _column("position", sa.Integer()),
        _column("description", sa.String(200)),
        _column("quantity", sa.Integer()),
        _column("unit_price", MONEY),
        _column("discount", MONEY),
        _column("amount", MONEY),
        sa.PrimaryKeyConstraint("id", name="pk_invoice_lines"),
        _same_tenant(t, "invoice_id", "invoices"),
        _check(t, "quantity_positive", "quantity > 0"),
        _check(t, "amounts_valid", "unit_price >= 0 AND discount >= 0 AND amount >= 0"),
    )
    op.create_index("ix_invoice_lines_invoice_id", t, ["invoice_id"])

    t = "credit_notes"
    _record(
        t,
        _column("invoice_id", sa.Uuid()),
        _column("number", sa.Integer()),
        _column("issued_on", sa.Date()),
        _column("amount", MONEY),
        _column("reason", sa.String(500)),
        _same_tenant(t, "invoice_id", "invoices"),
        sa.UniqueConstraint("tenant_id", "number", name="uq_credit_notes_tenant_id_number"),
        _check(t, "amount_positive", "amount > 0"),
    )
    op.create_index("ix_credit_notes_invoice_id", t, ["invoice_id"])

    t = "payments"
    _record(
        t,
        _column("member_id", sa.Uuid()),
        _column("branch_id", sa.Uuid()),
        _column("number", sa.Integer()),
        _column("received_on", sa.Date()),
        _column("amount", MONEY),
        _column("currency", sa.String(3)),
        _column("method_id", sa.Uuid()),
        _column("method_label", sa.String(100)),
        _column("reference", sa.String(100), nullable=True),
        _column("notes", sa.String(500), nullable=True),
        _column("request_key", sa.Uuid(), nullable=True),
        _same_tenant(t, "member_id", "members"),
        _same_tenant(t, "branch_id", "branches"),
        _same_tenant(t, "method_id", "lookup_values"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_payments_tenant_id_id"),
        sa.UniqueConstraint("tenant_id", "number", name="uq_payments_tenant_id_number"),
        sa.UniqueConstraint("tenant_id", "request_key", name="uq_payments_tenant_id_request_key"),
        _check(t, "amount_positive", "amount > 0"),
    )
    op.create_index(
        "uq_payments_reference",
        t,
        ["tenant_id", "method_id", sa.text("lower(reference)")],
        unique=True,
        postgresql_where=sa.text("reference IS NOT NULL"),
    )
    op.create_index("ix_payments_member_id", t, ["member_id"])
    op.create_index("ix_payments_tenant_id_received_on", t, ["tenant_id", "received_on"])

    t = "refunds"
    _record(
        t,
        _column("payment_id", sa.Uuid()),
        _column("refunded_on", sa.Date()),
        _column("amount", MONEY),
        _column("method_id", sa.Uuid()),
        _column("method_label", sa.String(100)),
        _column("reference", sa.String(100), nullable=True),
        _column("reason", sa.String(500)),
        _same_tenant(t, "payment_id", "payments"),
        _same_tenant(t, "method_id", "lookup_values"),
        _check(t, "amount_positive", "amount > 0"),
    )
    op.create_index("ix_refunds_payment_id", t, ["payment_id"])

    t = "allocations"
    op.create_table(
        t,
        _id(),
        _column("tenant_id", sa.Uuid()),
        _column("payment_id", sa.Uuid()),
        _column("invoice_id", sa.Uuid()),
        _column("amount", MONEY),
        _moment("created_at"),
        sa.PrimaryKeyConstraint("id", name="pk_allocations"),
        _same_tenant(t, "payment_id", "payments"),
        _same_tenant(t, "invoice_id", "invoices"),
        _check(t, "amount_not_zero", "amount <> 0"),
    )
    op.create_index("ix_allocations_payment_id", t, ["payment_id"])
    op.create_index("ix_allocations_invoice_id", t, ["invoice_id"])


def downgrade() -> None:
    for table in (
        "allocations",
        "refunds",
        "payments",
        "credit_notes",
        "invoice_lines",
        "invoices",
        "billing_settings",
    ):
        op.drop_table(table)
