"""Billing: issuing invoices, taking payments, correcting them, and reporting.

Every write runs under the gym lock, so numbering, duplicate checks and balances cannot race.
After anything that frees or adds money, `_apply_credit` puts unused payments towards unpaid
invoices, so a member never has both a debt and an unused advance.

A payment gateway, when added, records through `record_payment` with its transaction id as
`reference` and a `request_key`, the same way a person at the desk does.
"""

import datetime as dt
import uuid
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, ConflictError, ForbiddenError, NotFoundError
from app.modules.billing import money as calc
from app.modules.billing.models import (
    Allocation,
    BillingSettings,
    CreditNote,
    Invoice,
    InvoiceLine,
    Payment,
    Refund,
)
from app.modules.billing.money import ZERO
from app.modules.configuration.models import LookupCategory, LookupValue
from app.modules.members import service as members
from app.modules.members.models import Member
from app.modules.memberships.models import Subscription
from app.modules.tenants import service as tenants
from app.modules.tenants.models import Tenant

# Older dates are a correction of the books and need the senior permission.
BACKDATE_WITHOUT_APPROVAL = dt.timedelta(days=7)

DEFAULT_SETTINGS = {"tax_label": "Tax", "tax_rate": ZERO, "prices_include_tax": True}


# --- settings ----------------------------------------------------------------------------


def get_settings(session: Session, tenant_id: uuid.UUID) -> BillingSettings:
    row = session.get(BillingSettings, tenant_id)
    return row or BillingSettings(tenant_id=tenant_id, **DEFAULT_SETTINGS)


def save_settings(session: Session, tenant_id: uuid.UUID, values: dict) -> BillingSettings:
    """Applies to invoices issued from now on."""
    tenants.get_tenant(session, tenant_id, lock=True)
    settings = get_settings(session, tenant_id)
    for name, value in values.items():
        setattr(settings, name, value)
    session.add(settings)
    session.commit()
    return settings


# --- a member's account ------------------------------------------------------------------


@dataclass
class Ledger:
    """Everything billed to and paid by one member, with the sums that follow from it."""

    invoices: list[Invoice]
    payments: list[Payment]
    credit_notes: list[CreditNote]
    refunds: list[Refund]
    links: dict[tuple[uuid.UUID, uuid.UUID], Decimal]  # (payment, invoice) -> applied

    def credited(self, invoice: Invoice) -> Decimal:
        return sum((c.amount for c in self.credit_notes if c.invoice_id == invoice.id), ZERO)

    def paid(self, invoice: Invoice) -> Decimal:
        return sum((v for (_, i), v in self.links.items() if i == invoice.id), ZERO)

    def due(self, invoice: Invoice) -> Decimal:
        if invoice.voided_on:
            return ZERO
        return invoice.total - self.credited(invoice) - self.paid(invoice)

    def status(self, invoice: Invoice) -> str:
        if invoice.voided_on:
            return "void"
        if invoice.total and self.credited(invoice) == invoice.total:
            return "credited"
        if self.due(invoice) == 0:
            return "paid"
        return "partially_paid" if self.paid(invoice) else "due"

    def refunded(self, payment: Payment) -> Decimal:
        return sum((r.amount for r in self.refunds if r.payment_id == payment.id), ZERO)

    def available(self, payment: Payment) -> Decimal:
        """The part of a payment not yet used: the member's credit."""
        used = sum((v for (p, _), v in self.links.items() if p == payment.id), ZERO)
        return payment.amount - self.refunded(payment) - used

    def outstanding(self, currency: str) -> Decimal:
        return sum((self.due(i) for i in self.invoices if i.currency == currency), ZERO)

    def credit(self, currency: str) -> Decimal:
        return sum((self.available(p) for p in self.payments if p.currency == currency), ZERO)


def ledger(session: Session, member: Member) -> Ledger:

    def mine(model):
        return model.tenant_id == member.tenant_id, model.member_id == member.id

    invoices = list(session.scalars(select(Invoice).where(*mine(Invoice)).order_by(Invoice.number)))
    payments = list(session.scalars(select(Payment).where(*mine(Payment)).order_by(Payment.number)))
    invoice_ids, payment_ids = [i.id for i in invoices], [p.id for p in payments]
    credit_notes = session.scalars(
        select(CreditNote).where(CreditNote.invoice_id.in_(invoice_ids)).order_by(CreditNote.number)
    )
    refunds = session.scalars(
        select(Refund).where(Refund.payment_id.in_(payment_ids)).order_by(Refund.created_at)
    )
    links = defaultdict(lambda: ZERO)
    rows = session.execute(
        select(Allocation.payment_id, Allocation.invoice_id, func.sum(Allocation.amount))
        .where(Allocation.invoice_id.in_(invoice_ids))
        .group_by(Allocation.payment_id, Allocation.invoice_id)
    )
    for payment_id, invoice_id, amount in rows:
        links[payment_id, invoice_id] = amount
    return Ledger(invoices, payments, list(credit_notes), list(refunds), links)


def _allocate(
    session: Session, book: Ledger, payment: Payment, invoice: Invoice, amount: Decimal
) -> None:
    session.add(
        Allocation(
            tenant_id=payment.tenant_id,
            payment_id=payment.id,
            invoice_id=invoice.id,
            amount=amount,
        )
    )
    book.links[payment.id, invoice.id] = book.links.get((payment.id, invoice.id), ZERO) + amount


def _apply_credit(session: Session, member: Member) -> None:
    """Oldest money pays the oldest debt first."""
    session.flush()
    book = ledger(session, member)
    for payment in book.payments:
        for invoice in book.invoices:
            amount = min(book.available(payment), book.due(invoice))
            if amount > 0 and payment.currency == invoice.currency:
                _allocate(session, book, payment, invoice, amount)
    session.flush()


def _record(session, member, actor, event: str, detail: str, reason=None) -> None:
    members.record(session, member, actor, event, detail=detail, reason=reason)


def _lock(session: Session, member: Member) -> Tenant:
    tenant = tenants.get_tenant(session, member.tenant_id, lock=True)
    session.refresh(member)
    return tenant


def _next(session: Session, model, tenant_id: uuid.UUID) -> int:
    last = session.scalar(select(func.max(model.number)).where(model.tenant_id == tenant_id))
    return (last or 0) + 1


def _invoice_in(book: Ledger, invoice_id: uuid.UUID) -> Invoice:
    found = next((i for i in book.invoices if i.id == invoice_id), None)
    if found is None:
        raise NotFoundError("Invoice not found.")
    return found


# --- issuing invoices --------------------------------------------------------------------


@dataclass(frozen=True)
class Line:
    description: str
    quantity: int
    unit_price: Decimal
    discount: Decimal = ZERO


def _issue(
    session: Session,
    tenant: Tenant,
    member: Member,
    actor,
    lines: list[Line],
    subscription_id: uuid.UUID | None = None,
) -> Invoice:
    """The caller holds the gym lock and commits."""
    if any(line.discount > line.quantity * line.unit_price for line in lines):
        raise AppError("A discount cannot exceed its line.", code="invalid_discount")
    settings = get_settings(session, tenant.id)
    sums = calc.totals(
        [(line.quantity, line.unit_price, line.discount) for line in lines],
        settings.tax_rate,
        settings.prices_include_tax,
    )
    if max(sums.subtotal, sums.total) > calc.MAX_AMOUNT:
        raise AppError("The invoice total is too large.", code="amount_too_large")
    invoice = Invoice(
        tenant_id=tenant.id,
        member_id=member.id,
        branch_id=member.home_branch_id,
        subscription_id=subscription_id,
        number=_next(session, Invoice, tenant.id),
        issued_on=members.today(tenant),
        currency=tenant.currency,
        billed_to=member.full_name,
        seller_name=tenant.legal_name or tenant.name,
        seller_tax_id=tenant.tax_id,
        subtotal=sums.subtotal,
        discount_total=sums.discount_total,
        tax_label=settings.tax_label,
        tax_rate=settings.tax_rate,
        tax_inclusive=settings.prices_include_tax,
        tax_amount=sums.tax_amount,
        total=sums.total,
        created_by=actor.user_id,
        lines=[
            InvoiceLine(
                tenant_id=tenant.id,
                position=position,
                description=line.description,
                quantity=line.quantity,
                unit_price=line.unit_price,
                discount=line.discount,
                amount=line.quantity * line.unit_price - line.discount,
            )
            for position, line in enumerate(lines)
        ],
    )
    session.add(invoice)
    session.flush()
    _record(session, member, actor, "invoice_issued", f"{invoice.code}, {invoice.total}")
    _apply_credit(session, member)
    return invoice


def _subscription_line(subscription: Subscription) -> Line:
    # A price agreed below the plan's shows as a discount.
    unit_price = max(subscription.list_price, subscription.price)
    return Line(
        f"{subscription.plan_name} ({subscription.start_date} to {subscription.end_date})",
        1,
        unit_price,
        unit_price - subscription.price,
    )


def invoice_sale(
    session: Session, tenant: Tenant, member: Member, actor, subscription: Subscription
) -> None:
    """Called while a membership is being sold; the sale commits both together."""
    _issue(session, tenant, member, actor, [_subscription_line(subscription)], subscription.id)


def invoice_subscription(
    session: Session, member: Member, actor, subscription_id: uuid.UUID
) -> Invoice:
    """For a membership sold before billing existed, or whose invoice was voided."""
    tenant = _lock(session, member)
    subscription = session.scalars(
        select(Subscription).where(
            Subscription.tenant_id == member.tenant_id,
            Subscription.member_id == member.id,
            Subscription.id == subscription_id,
        )
    ).one_or_none()
    if subscription is None:
        raise NotFoundError("Membership not found.")
    live = session.scalar(
        select(Invoice.id).where(
            Invoice.subscription_id == subscription.id, Invoice.voided_on.is_(None)
        )
    )
    if live:
        raise ConflictError("This membership is already invoiced.", code="already_invoiced")
    invoice = _issue(
        session, tenant, member, actor, [_subscription_line(subscription)], subscription.id
    )
    session.commit()
    return invoice


def raise_invoice(session: Session, member: Member, actor, lines: list[Line]) -> Invoice:
    """Other agreed charges, such as a locker or a registration fee."""
    tenant = _lock(session, member)
    invoice = _issue(session, tenant, member, actor, lines)
    session.commit()
    return invoice


# --- corrections -------------------------------------------------------------------------


def _release(
    session: Session, book: Ledger, amount: Decimal, *, invoice=None, payment=None
) -> None:
    """Takes `amount` of applied money back off one invoice, or out of one payment."""
    for applied_payment in reversed(book.payments):
        for applied_invoice in reversed(book.invoices):
            if (invoice and applied_invoice.id != invoice.id) or (
                payment and applied_payment.id != payment.id
            ):
                continue
            taken = min(amount, book.links.get((applied_payment.id, applied_invoice.id), ZERO))
            if taken > 0:
                _allocate(session, book, applied_payment, applied_invoice, -taken)
                amount -= taken


def _void(session: Session, tenant: Tenant, member: Member, actor, invoice, reason: str) -> None:
    book = ledger(session, member)
    if invoice.voided_on:
        raise ConflictError("The invoice is already void.", code="invoice_void")
    if book.credited(invoice):
        raise ConflictError("An invoice with credit notes cannot be voided.", code="has_credit")
    _release(session, book, book.paid(invoice), invoice=invoice)
    invoice.voided_on, invoice.void_reason = members.today(tenant), reason
    _record(session, member, actor, "invoice_voided", invoice.code, reason)
    _apply_credit(session, member)


def void_invoice(
    session: Session, member: Member, actor, invoice_id: uuid.UUID, reason: str
) -> None:
    """For an invoice raised by mistake. Money paid towards it becomes the member's credit."""
    tenant = _lock(session, member)
    invoice = _invoice_in(ledger(session, member), invoice_id)
    _void(session, tenant, member, actor, invoice, reason)
    session.commit()


def void_unused_sale(
    session: Session, tenant: Tenant, member: Member, actor, subscription: Subscription
) -> None:
    """A membership cancelled before it started is not owed for."""
    book = ledger(session, member)
    for invoice in book.invoices:
        unused = invoice.subscription_id == subscription.id and not invoice.voided_on
        if unused and not book.credited(invoice):
            reason = "Membership cancelled before it started."
            _void(session, tenant, member, actor, invoice, reason)


def credit_invoice(
    session: Session,
    member: Member,
    actor,
    invoice_id: uuid.UUID,
    amount: Decimal,
    reason: str,
) -> None:
    """Reduces what is owed. Anything already paid beyond that becomes the member's credit."""
    tenant = _lock(session, member)
    book = ledger(session, member)
    invoice = _invoice_in(book, invoice_id)
    remaining = ZERO if invoice.voided_on else invoice.total - book.credited(invoice)
    if amount > remaining:
        raise ConflictError(f"At most {remaining} can be credited.", code="amount_too_large")
    note = CreditNote(
        tenant_id=tenant.id,
        invoice_id=invoice.id,
        number=_next(session, CreditNote, tenant.id),
        issued_on=members.today(tenant),
        amount=amount,
        reason=reason,
        created_by=actor.user_id,
    )
    session.add(note)
    session.flush()
    excess = book.paid(invoice) - (remaining - amount)
    if excess > 0:
        _release(session, book, excess, invoice=invoice)
    _record(session, member, actor, "credit_note_issued", f"{invoice.code}, {amount}", reason)
    _apply_credit(session, member)
    session.commit()


# --- money in and out --------------------------------------------------------------------


def _method(session: Session, tenant_id: uuid.UUID, method_id: uuid.UUID) -> LookupValue:
    method = session.scalars(
        select(LookupValue).where(
            LookupValue.tenant_id == tenant_id,
            LookupValue.id == method_id,
            LookupValue.category == LookupCategory.PAYMENT_METHOD,
            LookupValue.is_active,
        )
    ).one_or_none()
    if method is None:
        raise NotFoundError("Payment method not found.")
    return method


def record_payment(
    session: Session,
    member: Member,
    actor,
    *,
    amount: Decimal,
    method_id: uuid.UUID,
    reference: str | None,
    received_on: dt.date | None,
    notes: str | None,
    invoice_id: uuid.UUID | None,
    request_key: uuid.UUID | None,
    is_senior: bool,
) -> Payment:
    """Pays `invoice_id` first if given, then the oldest debts; the rest is kept as credit."""
    tenant = _lock(session, member)
    if request_key:
        earlier = session.scalars(
            select(Payment).where(
                Payment.tenant_id == tenant.id, Payment.request_key == request_key
            )
        ).one_or_none()
        if earlier:
            if (earlier.member_id, earlier.amount) != (member.id, amount):
                raise ConflictError("That request was already used.", code="request_reused")
            return earlier

    method = _method(session, tenant.id, method_id)
    today = members.today(tenant)
    received_on = received_on or today
    if received_on > today:
        raise AppError("A payment cannot be dated in the future.", code="invalid_date")
    if received_on < today - BACKDATE_WITHOUT_APPROVAL and not is_senior:
        raise ForbiddenError("Only an owner or admin can record a payment that old.")
    if reference:
        used = session.scalar(
            select(Payment.number).where(
                Payment.tenant_id == tenant.id,
                Payment.method_id == method.id,
                func.lower(Payment.reference) == reference.lower(),
            )
        )
        if used:
            raise ConflictError(
                f"That reference is already on receipt RCP-{used:06d}.",
                code="duplicate_reference",
            )

    payment = Payment(
        tenant_id=tenant.id,
        member_id=member.id,
        branch_id=member.home_branch_id,
        number=_next(session, Payment, tenant.id),
        received_on=received_on,
        amount=amount,
        currency=tenant.currency,
        method_id=method.id,
        method_label=method.label,
        reference=reference,
        notes=notes,
        request_key=request_key,
        created_by=actor.user_id,
    )
    session.add(payment)
    session.flush()
    if invoice_id:
        book = ledger(session, member)
        invoice = _invoice_in(book, invoice_id)
        applied = min(amount, book.due(invoice))
        if applied <= 0 or invoice.currency != payment.currency:
            raise ConflictError("Nothing is due on that invoice.", code="nothing_due")
        _allocate(session, book, payment, invoice, applied)
    _record(session, member, actor, "payment_received", f"{payment.code}, {amount}")
    _apply_credit(session, member)
    session.commit()
    return payment


def refund_payment(
    session: Session,
    member: Member,
    actor,
    payment_id: uuid.UUID,
    *,
    amount: Decimal,
    method_id: uuid.UUID,
    reference: str | None,
    reason: str,
) -> None:
    """Returns money: unused credit first, then invoices it had paid become due again."""
    tenant = _lock(session, member)
    book = ledger(session, member)
    payment = next((p for p in book.payments if p.id == payment_id), None)
    if payment is None:
        raise NotFoundError("Payment not found.")
    refundable = payment.amount - book.refunded(payment)
    if amount > refundable:
        raise ConflictError(f"At most {refundable} can be refunded.", code="amount_too_large")
    method = _method(session, tenant.id, method_id)
    shortfall = amount - book.available(payment)
    if shortfall > 0:
        _release(session, book, shortfall, payment=payment)
    session.add(
        Refund(
            tenant_id=tenant.id,
            payment_id=payment.id,
            refunded_on=members.today(tenant),
            amount=amount,
            method_id=method.id,
            method_label=method.label,
            reference=reference,
            reason=reason,
            created_by=actor.user_id,
        )
    )
    _record(session, member, actor, "refund_recorded", f"{payment.code}, {amount}", reason)
    _apply_credit(session, member)
    session.commit()


# --- reporting ---------------------------------------------------------------------------


def _scoped(query, column, scope: members.Scope, branch_id: uuid.UUID | None):
    if scope is not None:
        query = query.where(column.in_(scope))
    if branch_id:
        query = query.where(column == branch_id)
    return query


def _balances(tenant: Tenant):
    """Per invoice still in force, what is left to pay."""
    credited = (
        select(func.coalesce(func.sum(CreditNote.amount), 0))
        .where(CreditNote.invoice_id == Invoice.id)
        .scalar_subquery()
    )
    paid = (
        select(func.coalesce(func.sum(Allocation.amount), 0))
        .where(Allocation.invoice_id == Invoice.id)
        .scalar_subquery()
    )
    return select(
        Invoice.member_id,
        Invoice.issued_on,
        (Invoice.total - credited - paid).label("due"),
    ).where(
        Invoice.tenant_id == tenant.id,
        Invoice.currency == tenant.currency,
        Invoice.voided_on.is_(None),
    )


def unpaid(session: Session, tenant: Tenant) -> list[tuple[uuid.UUID, Decimal, dt.date]]:
    """(member, amount owed, date of the oldest unpaid invoice) for everyone who owes."""
    balances = _balances(tenant).subquery()
    rows = session.execute(
        select(
            balances.c.member_id,
            func.sum(balances.c.due),
            func.min(balances.c.issued_on),
        )
        .where(balances.c.due > 0)
        .group_by(balances.c.member_id)
    )
    return [(member, calc.money(Decimal(due)), since) for member, due, since in rows]


def dues(
    session: Session,
    tenant: Tenant,
    scope: members.Scope,
    *,
    branch_id: uuid.UUID | None,
    page: int,
    page_size: int,
) -> tuple[list[tuple[Member, Decimal, dt.date]], int, Decimal]:
    """Members who owe money, largest first. Grouped by the member's current home branch."""
    balances = _balances(tenant).subquery()
    owed = (
        select(
            balances.c.member_id,
            func.sum(balances.c.due).label("due"),
            func.min(balances.c.issued_on).label("since"),
        )
        .where(balances.c.due > 0)
        .group_by(balances.c.member_id)
        .subquery()
    )
    query = select(Member, owed.c.due, owed.c.since).join(owed, owed.c.member_id == Member.id)
    query = _scoped(query, Member.home_branch_id, scope, branch_id)
    everyone = query.subquery()
    total, amount = session.execute(
        select(func.count(), func.coalesce(func.sum(everyone.c.due), 0)).select_from(everyone)
    ).one()
    rows = session.execute(
        query.order_by(owed.c.due.desc(), Member.member_number)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return [tuple(row) for row in rows], total, calc.money(Decimal(amount))


def summary(
    session: Session,
    tenant: Tenant,
    scope: members.Scope,
    *,
    first: dt.date,
    last: dt.date,
    branch_id: uuid.UUID | None,
) -> dict:
    """What happened between two dates (inclusive), in the gym's currency."""

    def total(query, column) -> Decimal:
        query = _scoped(query.where(column.between(first, last)), column_branch, scope, branch_id)
        return calc.money(Decimal(session.scalar(query) or 0))

    column_branch = Payment.branch_id
    payments = select(func.sum(Payment.amount)).where(
        Payment.tenant_id == tenant.id, Payment.currency == tenant.currency
    )
    collected = total(payments, Payment.received_on)
    refunds = (
        select(func.sum(Refund.amount))
        .join(Payment, Payment.id == Refund.payment_id)
        .where(Payment.tenant_id == tenant.id, Payment.currency == tenant.currency)
    )
    refunded = total(refunds, Refund.refunded_on)
    by_method = session.execute(
        _scoped(
            select(Payment.method_label, func.sum(Payment.amount))
            .where(
                Payment.tenant_id == tenant.id,
                Payment.currency == tenant.currency,
                Payment.received_on.between(first, last),
            )
            .group_by(Payment.method_label)
            .order_by(Payment.method_label),
            Payment.branch_id,
            scope,
            branch_id,
        )
    ).all()

    column_branch = Invoice.branch_id
    invoices = select(func.sum(Invoice.total)).where(
        Invoice.tenant_id == tenant.id,
        Invoice.currency == tenant.currency,
        Invoice.voided_on.is_(None),
    )
    invoiced = total(invoices, Invoice.issued_on)
    notes = (
        select(func.sum(CreditNote.amount))
        .join(Invoice, Invoice.id == CreditNote.invoice_id)
        .where(Invoice.tenant_id == tenant.id, Invoice.currency == tenant.currency)
    )
    credited = total(notes, CreditNote.issued_on)
    _, _, outstanding = dues(session, tenant, scope, branch_id=branch_id, page=1, page_size=1)
    return {
        "currency": tenant.currency,
        "collected": collected,
        "refunded": refunded,
        "net_collected": collected - refunded,
        "invoiced": invoiced,
        "credited": credited,
        "outstanding": outstanding,
        "by_method": [{"method": label, "amount": amount} for label, amount in by_method],
    }


def payments_between(
    session: Session,
    tenant: Tenant,
    scope: members.Scope,
    *,
    first: dt.date,
    last: dt.date,
    branch_id: uuid.UUID | None,
    page: int,
    page_size: int,
) -> tuple[list[tuple[Payment, Member]], int]:
    query = (
        select(Payment, Member)
        .join(Member, Member.id == Payment.member_id)
        .where(Payment.tenant_id == tenant.id, Payment.received_on.between(first, last))
    )
    query = _scoped(query, Payment.branch_id, scope, branch_id)
    total = session.scalar(select(func.count()).select_from(query.subquery()))
    rows = session.execute(
        query.order_by(Payment.number.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return [(payment, member) for payment, member in rows], total
