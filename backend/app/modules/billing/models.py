"""Invoices, payments, credit notes and refunds.

Financial records are only ever added. An invoice is corrected by voiding it or by a credit note,
money is returned by a refund, and `Allocation` rows (which may be negative) record which payment
covers which invoice. Balances are always calculated from these rows.
"""

import datetime as dt
import uuid
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

Money = Numeric(12, 2)


def _same_tenant(column: str, table: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["tenant_id", column], [f"{table}.tenant_id", f"{table}.id"], ondelete="RESTRICT"
    )


class _Record(UUIDPrimaryKeyMixin):
    tenant_id: Mapped[uuid.UUID]
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class BillingSettings(TimestampMixin, Base):
    __tablename__ = "billing_settings"
    __table_args__ = (CheckConstraint("tax_rate BETWEEN 0 AND 100", name="rate_valid"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="RESTRICT"), primary_key=True
    )
    tax_label: Mapped[str] = mapped_column(String(30))
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    prices_include_tax: Mapped[bool]


class Invoice(_Record, Base):
    __tablename__ = "invoices"
    __table_args__ = (
        _same_tenant("member_id", "members"),
        _same_tenant("branch_id", "branches"),
        _same_tenant("subscription_id", "subscriptions"),
        UniqueConstraint("tenant_id", "id"),
        UniqueConstraint("tenant_id", "number"),
        # One live invoice for each membership sold.
        Index(
            "uq_invoices_subscription_id",
            "subscription_id",
            unique=True,
            postgresql_where=text("voided_on IS NULL"),
        ),
        Index("ix_invoices_member_id", "member_id"),
        Index("ix_invoices_tenant_id_issued_on", "tenant_id", "issued_on"),
        CheckConstraint("total >= 0 AND tax_amount >= 0", name="amounts_valid"),
        CheckConstraint("(voided_on IS NULL) = (void_reason IS NULL)", name="void_complete"),
    )

    member_id: Mapped[uuid.UUID]
    branch_id: Mapped[uuid.UUID]  # the member's home branch when issued
    subscription_id: Mapped[uuid.UUID | None]
    number: Mapped[int]
    issued_on: Mapped[dt.date]
    currency: Mapped[str] = mapped_column(String(3))
    billed_to: Mapped[str] = mapped_column(String(200))
    seller_name: Mapped[str] = mapped_column(String(200))
    seller_tax_id: Mapped[str | None] = mapped_column(String(50))
    subtotal: Mapped[Decimal] = mapped_column(Money)  # before discounts
    discount_total: Mapped[Decimal] = mapped_column(Money)
    tax_label: Mapped[str] = mapped_column(String(30))
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    tax_inclusive: Mapped[bool]
    tax_amount: Mapped[Decimal] = mapped_column(Money)
    total: Mapped[Decimal] = mapped_column(Money)
    voided_on: Mapped[dt.date | None]
    void_reason: Mapped[str | None] = mapped_column(String(500))

    lines: Mapped[list["InvoiceLine"]] = relationship(
        cascade="all, delete-orphan", order_by="InvoiceLine.position", lazy="selectin"
    )

    @property
    def code(self) -> str:
        return f"INV-{self.number:06d}"


class InvoiceLine(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "invoice_lines"
    __table_args__ = (
        _same_tenant("invoice_id", "invoices"),
        Index("ix_invoice_lines_invoice_id", "invoice_id"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("unit_price >= 0 AND discount >= 0 AND amount >= 0", name="amounts_valid"),
    )

    tenant_id: Mapped[uuid.UUID]
    invoice_id: Mapped[uuid.UUID]
    position: Mapped[int]
    description: Mapped[str] = mapped_column(String(200))
    quantity: Mapped[int]
    unit_price: Mapped[Decimal] = mapped_column(Money)
    discount: Mapped[Decimal] = mapped_column(Money)
    amount: Mapped[Decimal] = mapped_column(Money)


class CreditNote(_Record, Base):
    """Reduces what is owed on an invoice."""

    __tablename__ = "credit_notes"
    __table_args__ = (
        _same_tenant("invoice_id", "invoices"),
        UniqueConstraint("tenant_id", "number"),
        CheckConstraint("amount > 0", name="amount_positive"),
        Index("ix_credit_notes_invoice_id", "invoice_id"),
    )

    invoice_id: Mapped[uuid.UUID]
    number: Mapped[int]
    issued_on: Mapped[dt.date]
    amount: Mapped[Decimal] = mapped_column(Money)
    reason: Mapped[str] = mapped_column(String(500))

    @property
    def code(self) -> str:
        return f"CN-{self.number:06d}"


class Payment(_Record, Base):
    __tablename__ = "payments"
    __table_args__ = (
        _same_tenant("member_id", "members"),
        _same_tenant("branch_id", "branches"),
        _same_tenant("method_id", "lookup_values"),
        UniqueConstraint("tenant_id", "id"),
        UniqueConstraint("tenant_id", "number"),
        UniqueConstraint("tenant_id", "request_key"),  # a resent request records once
        Index(
            "uq_payments_reference",
            "tenant_id",
            "method_id",
            text("lower(reference)"),
            unique=True,
            postgresql_where=text("reference IS NOT NULL"),
        ),
        Index("ix_payments_member_id", "member_id"),
        Index("ix_payments_tenant_id_received_on", "tenant_id", "received_on"),
        CheckConstraint("amount > 0", name="amount_positive"),
    )

    member_id: Mapped[uuid.UUID]
    branch_id: Mapped[uuid.UUID]
    number: Mapped[int]
    received_on: Mapped[dt.date]
    amount: Mapped[Decimal] = mapped_column(Money)
    currency: Mapped[str] = mapped_column(String(3))
    method_id: Mapped[uuid.UUID]
    method_label: Mapped[str] = mapped_column(String(100))
    reference: Mapped[str | None] = mapped_column(String(100))
    notes: Mapped[str | None] = mapped_column(String(500))
    request_key: Mapped[uuid.UUID | None]

    @property
    def code(self) -> str:
        return f"RCP-{self.number:06d}"


class Refund(_Record, Base):
    __tablename__ = "refunds"
    __table_args__ = (
        _same_tenant("payment_id", "payments"),
        _same_tenant("method_id", "lookup_values"),
        CheckConstraint("amount > 0", name="amount_positive"),
        Index("ix_refunds_payment_id", "payment_id"),
    )

    payment_id: Mapped[uuid.UUID]
    refunded_on: Mapped[dt.date]
    amount: Mapped[Decimal] = mapped_column(Money)
    method_id: Mapped[uuid.UUID]
    method_label: Mapped[str] = mapped_column(String(100))
    reference: Mapped[str | None] = mapped_column(String(100))
    reason: Mapped[str] = mapped_column(String(500))


class Allocation(UUIDPrimaryKeyMixin, Base):
    """Money from a payment applied to an invoice; negative when taken back off it."""

    __tablename__ = "allocations"
    __table_args__ = (
        _same_tenant("payment_id", "payments"),
        _same_tenant("invoice_id", "invoices"),
        CheckConstraint("amount <> 0", name="amount_not_zero"),
        Index("ix_allocations_payment_id", "payment_id"),
        Index("ix_allocations_invoice_id", "invoice_id"),
    )

    tenant_id: Mapped[uuid.UUID]
    payment_id: Mapped[uuid.UUID]
    invoice_id: Mapped[uuid.UUID]
    amount: Mapped[Decimal] = mapped_column(Money)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
