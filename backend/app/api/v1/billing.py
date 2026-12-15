"""Billing endpoints: a member's account, corrections, settings and reports."""

import datetime as dt
import uuid
from typing import Annotated

from fastapi import APIRouter

from app.api.deps import (
    DbSession,
    PageNumber,
    PageSize,
    require_gym_wide,
    require_in_any_branch,
)
from app.api.v1.billing_schemas import (
    AccountOut,
    CreditIn,
    CreditNoteOut,
    DueOut,
    InvoiceIn,
    InvoiceOut,
    LineOut,
    PaymentIn,
    PaymentOut,
    ReceiptOut,
    RefundIn,
    RefundOut,
    SettingsBody,
    SettingsOut,
    SummaryOut,
    VoidIn,
)
from app.core.errors import AppError, ForbiddenError
from app.core.responses import DataResponse, PageMeta, PageResponse
from app.modules.access import service as access
from app.modules.access.permissions import Permission
from app.modules.billing import service as billing
from app.modules.members import service as members
from app.modules.members.models import Member

router = APIRouter(prefix="/tenants/{tenant_id}", tags=["billing"])

Read = Annotated[access.TenantContext, require_in_any_branch(Permission.BILLING_READ)]
Record = Annotated[access.TenantContext, require_in_any_branch(Permission.BILLING_RECORD)]
Senior = Annotated[access.TenantContext, require_in_any_branch(Permission.BILLING_ADMIN)]
SettingsAdmin = Annotated[access.TenantContext, require_gym_wide(Permission.BILLING_ADMIN)]


# --- settings ----------------------------------------------------------------------------


@router.get("/billing/settings", response_model=DataResponse[SettingsOut])
def get_settings(context: Read, db: DbSession):
    settings = billing.get_settings(db, context.tenant.id)
    return DataResponse(data=SettingsOut.model_validate(settings))


@router.put("/billing/settings", response_model=DataResponse[SettingsOut])
def put_settings(body: SettingsBody, context: SettingsAdmin, db: DbSession):
    settings = billing.save_settings(db, context.tenant.id, body.model_dump())
    return DataResponse(data=SettingsOut.model_validate(settings))


# --- a member's account ------------------------------------------------------------------


def _member(
    db: DbSession, context: access.TenantContext, member_id: uuid.UUID, permission
) -> Member:
    """404 if the person may not see the member; 403 if they see it but may not do this."""
    scope = context.branch_scope(Permission.MEMBER_READ)
    member = members.get_member(db, context.tenant.id, member_id, scope)
    if not context.has(permission, member.home_branch_id):
        raise ForbiddenError("You do not have permission to do this.")
    return member


def _actor(context: access.TenantContext) -> members.Actor:
    return members.Actor(context.user.id, context.membership.full_name)


def account_of(db: DbSession, context, member: Member) -> DataResponse[AccountOut]:
    book = billing.ledger(db, member)
    invoices = [
        InvoiceOut(
            **{
                name: getattr(invoice, name)
                for name in InvoiceOut.model_fields
                if name not in ("status", "paid", "credited", "due", "lines", "credit_notes")
            },
            status=book.status(invoice),
            paid=book.paid(invoice),
            credited=book.credited(invoice),
            due=book.due(invoice),
            lines=[LineOut.model_validate(line) for line in invoice.lines],
            credit_notes=[
                CreditNoteOut.model_validate(note)
                for note in book.credit_notes
                if note.invoice_id == invoice.id
            ],
        )
        for invoice in reversed(book.invoices)
    ]
    payments = [
        PaymentOut(
            **{
                name: getattr(payment, name)
                for name in PaymentOut.model_fields
                if name not in ("unused", "refunded", "refunds")
            },
            unused=book.available(payment),
            refunded=book.refunded(payment),
            refunds=[
                RefundOut.model_validate(r) for r in book.refunds if r.payment_id == payment.id
            ],
        )
        for payment in reversed(book.payments)
    ]
    currency = context.tenant.currency
    return DataResponse(
        data=AccountOut(
            currency=currency,
            outstanding=book.outstanding(currency),
            credit=book.credit(currency),
            invoices=invoices,
            payments=payments,
        )
    )


@router.get("/members/{member_id}/billing", response_model=DataResponse[AccountOut])
def view_account(member_id: uuid.UUID, context: Read, db: DbSession):
    return account_of(db, context, _member(db, context, member_id, Permission.BILLING_READ))


# Each write answers with the account as it now stands.
@router.post(
    "/members/{member_id}/invoices", status_code=201, response_model=DataResponse[AccountOut]
)
def raise_invoice(member_id: uuid.UUID, body: InvoiceIn, context: Record, db: DbSession):
    member = _member(db, context, member_id, Permission.BILLING_RECORD)
    senior = context.has(Permission.BILLING_ADMIN, member.home_branch_id)
    if any(line.discount for line in body.lines) and not senior:
        raise ForbiddenError("Only an owner or admin can give a discount.")
    lines = [billing.Line(**line.model_dump()) for line in body.lines]
    billing.raise_invoice(db, member, _actor(context), lines)
    return account_of(db, context, member)


@router.post(
    "/members/{member_id}/subscriptions/{subscription_id}/invoice",
    status_code=201,
    response_model=DataResponse[AccountOut],
)
def invoice_subscription(
    member_id: uuid.UUID, subscription_id: uuid.UUID, context: Record, db: DbSession
):
    member = _member(db, context, member_id, Permission.BILLING_RECORD)
    billing.invoice_subscription(db, member, _actor(context), subscription_id)
    return account_of(db, context, member)


@router.post(
    "/members/{member_id}/invoices/{invoice_id}/void",
    response_model=DataResponse[AccountOut],
)
def void_invoice(
    member_id: uuid.UUID, invoice_id: uuid.UUID, body: VoidIn, context: Senior, db: DbSession
):
    member = _member(db, context, member_id, Permission.BILLING_ADMIN)
    billing.void_invoice(db, member, _actor(context), invoice_id, body.reason)
    return account_of(db, context, member)


@router.post(
    "/members/{member_id}/invoices/{invoice_id}/credit",
    status_code=201,
    response_model=DataResponse[AccountOut],
)
def credit_invoice(
    member_id: uuid.UUID, invoice_id: uuid.UUID, body: CreditIn, context: Senior, db: DbSession
):
    member = _member(db, context, member_id, Permission.BILLING_ADMIN)
    billing.credit_invoice(db, member, _actor(context), invoice_id, body.amount, body.reason)
    return account_of(db, context, member)


@router.post(
    "/members/{member_id}/payments", status_code=201, response_model=DataResponse[AccountOut]
)
def record_payment(member_id: uuid.UUID, body: PaymentIn, context: Record, db: DbSession):
    member = _member(db, context, member_id, Permission.BILLING_RECORD)
    values = body.model_dump()
    values["reference"] = values["reference"] or None
    billing.record_payment(
        db,
        member,
        _actor(context),
        is_senior=context.has(Permission.BILLING_ADMIN, member.home_branch_id),
        **values,
    )
    return account_of(db, context, member)


@router.post(
    "/members/{member_id}/payments/{payment_id}/refund",
    status_code=201,
    response_model=DataResponse[AccountOut],
)
def refund_payment(
    member_id: uuid.UUID, payment_id: uuid.UUID, body: RefundIn, context: Senior, db: DbSession
):
    member = _member(db, context, member_id, Permission.BILLING_ADMIN)
    values = body.model_dump()
    values["reference"] = values["reference"] or None
    billing.refund_payment(db, member, _actor(context), payment_id, **values)
    return account_of(db, context, member)


# --- reports -----------------------------------------------------------------------------


@router.get("/billing/dues", response_model=PageResponse[DueOut])
def list_dues(
    context: Read,
    db: DbSession,
    branch_id: uuid.UUID | None = None,
    page: PageNumber = 1,
    page_size: PageSize = 20,
):
    rows, total, _ = billing.dues(
        db,
        context.tenant,
        context.branch_scope(Permission.BILLING_READ),
        branch_id=branch_id,
        page=page,
        page_size=page_size,
    )
    data = [
        DueOut(
            member_id=member.id,
            member_code=member.code,
            full_name=member.full_name,
            phone=member.phone,
            due=due,
            since=since,
        )
        for member, due, since in rows
    ]
    return PageResponse(data=data, meta=PageMeta(page=page, page_size=page_size, total=total))


def _period(context, first: dt.date | None, last: dt.date | None) -> tuple[dt.date, dt.date]:
    """Defaults to the current month so far."""
    last = last or members.today(context.tenant)
    first = first or last.replace(day=1)
    if first > last or (last - first).days > 366:
        raise AppError("Choose a period of at most a year.", code="invalid_period")
    return first, last


@router.get("/billing/summary", response_model=DataResponse[SummaryOut])
def summary(
    context: Senior,
    db: DbSession,
    first: dt.date | None = None,
    last: dt.date | None = None,
    branch_id: uuid.UUID | None = None,
):
    first, last = _period(context, first, last)
    result = billing.summary(
        db,
        context.tenant,
        context.branch_scope(Permission.BILLING_ADMIN),
        first=first,
        last=last,
        branch_id=branch_id,
    )
    return DataResponse(data=SummaryOut(**result))


@router.get("/billing/payments", response_model=PageResponse[ReceiptOut])
def list_payments(
    context: Senior,
    db: DbSession,
    first: dt.date | None = None,
    last: dt.date | None = None,
    branch_id: uuid.UUID | None = None,
    page: PageNumber = 1,
    page_size: PageSize = 20,
):
    first, last = _period(context, first, last)
    rows, total = billing.payments_between(
        db,
        context.tenant,
        context.branch_scope(Permission.BILLING_ADMIN),
        first=first,
        last=last,
        branch_id=branch_id,
        page=page,
        page_size=page_size,
    )
    data = [
        ReceiptOut(
            code=payment.code,
            received_on=payment.received_on,
            amount=payment.amount,
            currency=payment.currency,
            method_label=payment.method_label,
            member_id=member.id,
            member_code=member.code,
            full_name=member.full_name,
        )
        for payment, member in rows
    ]
    return PageResponse(data=data, meta=PageMeta(page=page, page_size=page_size, total=total))
