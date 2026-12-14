"""Bodies for billing endpoints."""

import datetime as dt
import uuid
from decimal import Decimal
from typing import Annotated

from pydantic import Field, StringConstraints

from app.api.v1.schemas import Input, Output

Amount = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]
Price = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
Rate = Annotated[Decimal, Field(ge=0, le=100, max_digits=5, decimal_places=2)]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
Description = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Reference = Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Notes = Annotated[str, StringConstraints(max_length=500)]


class SettingsBody(Input):
    tax_label: Label
    tax_rate: Rate
    prices_include_tax: bool


class SettingsOut(Output):
    tax_label: str
    tax_rate: Decimal
    prices_include_tax: bool


class LineIn(Input):
    description: Description
    quantity: Annotated[int, Field(ge=1, le=1000)] = 1
    unit_price: Price
    discount: Price = Decimal("0")


class InvoiceIn(Input):
    lines: Annotated[list[LineIn], Field(min_length=1, max_length=50)]


class PaymentIn(Input):
    amount: Amount
    method_id: uuid.UUID
    reference: Reference | None = None
    received_on: dt.date | None = None
    notes: Notes | None = None
    invoice_id: uuid.UUID | None = None
    # A new value per payment attempt, so that sending it twice records it once.
    request_key: uuid.UUID | None = None


class VoidIn(Input):
    reason: Reason


class CreditIn(VoidIn):
    amount: Amount


class RefundIn(CreditIn):
    method_id: uuid.UUID
    reference: Reference | None = None


class LineOut(Output):
    description: str
    quantity: int
    unit_price: Decimal
    discount: Decimal
    amount: Decimal


class CreditNoteOut(Output):
    code: str
    issued_on: dt.date
    amount: Decimal
    reason: str


class InvoiceOut(Output):
    id: uuid.UUID
    code: str
    subscription_id: uuid.UUID | None
    issued_on: dt.date
    currency: str
    billed_to: str
    seller_name: str
    seller_tax_id: str | None
    subtotal: Decimal
    discount_total: Decimal
    tax_label: str
    tax_rate: Decimal
    tax_inclusive: bool
    tax_amount: Decimal
    total: Decimal
    status: str
    paid: Decimal
    credited: Decimal
    due: Decimal
    void_reason: str | None
    lines: list[LineOut]
    credit_notes: list[CreditNoteOut]


class RefundOut(Output):
    refunded_on: dt.date
    amount: Decimal
    method_label: str
    reason: str


class PaymentOut(Output):
    id: uuid.UUID
    code: str
    received_on: dt.date
    amount: Decimal
    currency: str
    method_label: str
    reference: str | None
    notes: str | None
    unused: Decimal
    refunded: Decimal
    refunds: list[RefundOut]


class AccountOut(Output):
    """A member's billing position, newest records first."""

    currency: str
    outstanding: Decimal
    credit: Decimal
    invoices: list[InvoiceOut]
    payments: list[PaymentOut]


class DueOut(Output):
    member_id: uuid.UUID
    member_code: str
    full_name: str
    phone: str
    due: Decimal
    since: dt.date


class DuesOut(Output):
    currency: str
    outstanding: Decimal
    members: list[DueOut]


class MethodTotalOut(Output):
    method: str
    amount: Decimal


class SummaryOut(Output):
    currency: str
    collected: Decimal
    refunded: Decimal
    net_collected: Decimal
    invoiced: Decimal
    credited: Decimal
    outstanding: Decimal
    by_method: list[MethodTotalOut]


class ReceiptOut(Output):
    code: str
    received_on: dt.date
    amount: Decimal
    currency: str
    method_label: str
    member_id: uuid.UUID
    member_code: str
    full_name: str
