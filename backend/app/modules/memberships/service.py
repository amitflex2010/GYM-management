"""Plans, selling and renewing, freezes and the other lifecycle changes, and renewal lists.

Every write locks the gym row first, then re-reads what it changes. The history of a
subscription is kept in the member's history.
"""

import datetime as dt
import uuid
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from app.core.errors import AppError, ConflictError, ForbiddenError, NotFoundError
from app.modules.billing import service as billing
from app.modules.members import service as members
from app.modules.members.models import Member, MemberStatus
from app.modules.memberships import rules
from app.modules.memberships.models import (
    EndedAs,
    Freeze,
    MembershipPlan,
    Subscription,
    SubscriptionKind,
)
from app.modules.memberships.rules import ONE_DAY, Status
from app.modules.tenants import service as tenants
from app.modules.tenants.models import Tenant

MAX_BACKDATE = dt.timedelta(days=5 * 366)
MAX_ADVANCE = dt.timedelta(days=366)


# --- plans -------------------------------------------------------------------------------


def list_plans(
    session: Session, tenant_id: uuid.UUID, include_inactive: bool
) -> list[MembershipPlan]:
    query = select(MembershipPlan).where(MembershipPlan.tenant_id == tenant_id)
    if not include_inactive:
        query = query.where(MembershipPlan.is_active)
    return list(session.scalars(query.order_by(func.lower(MembershipPlan.name))))


def get_plan(session: Session, tenant_id: uuid.UUID, plan_id: uuid.UUID) -> MembershipPlan:
    plan = session.scalars(
        select(MembershipPlan).where(
            MembershipPlan.tenant_id == tenant_id, MembershipPlan.id == plan_id
        )
    ).one_or_none()
    if plan is None:
        raise NotFoundError("Plan not found.")
    return plan


def save_plan(
    session: Session, tenant_id: uuid.UUID, plan_id: uuid.UUID | None, values: dict
) -> MembershipPlan:
    """Creates a plan when `plan_id` is None. Sold subscriptions keep their own terms."""
    tenants.get_tenant(session, tenant_id, lock=True)
    if plan_id:
        plan = get_plan(session, tenant_id, plan_id)
    else:
        plan = MembershipPlan(tenant_id=tenant_id)
    for branch_id in values.get("branch_ids") or []:
        tenants.get_branch(session, tenant_id, branch_id)
    try:
        with session.begin_nested():
            for name, value in values.items():
                setattr(plan, name, value)
            session.add(plan)
    except IntegrityError as error:
        if error.orig.diag.constraint_name != "uq_membership_plans_tenant_id_name":
            raise
        raise ConflictError("A plan with that name already exists.", code="name_taken") from error
    session.commit()
    return plan


# --- reading -----------------------------------------------------------------------------


def list_subscriptions(session: Session, member: Member) -> list[Subscription]:
    """Newest first."""
    return list(
        session.scalars(
            select(Subscription)
            .where(Subscription.tenant_id == member.tenant_id, Subscription.member_id == member.id)
            .order_by(Subscription.start_date.desc(), Subscription.created_at.desc())
        )
    )


def _lock(session: Session, member: Member) -> Tenant:
    tenant = tenants.get_tenant(session, member.tenant_id, lock=True)
    session.refresh(member)
    return tenant


def _find(session: Session, member: Member, subscription_id: uuid.UUID) -> Subscription:
    subscription = session.scalars(
        select(Subscription)
        .where(
            Subscription.tenant_id == member.tenant_id,
            Subscription.member_id == member.id,
            Subscription.id == subscription_id,
        )
        .execution_options(populate_existing=True)
    ).one_or_none()
    if subscription is None:
        raise NotFoundError("Membership not found.")
    return subscription


def _require(subscription: Subscription, today: dt.date, *allowed: Status) -> Status:
    status = rules.status_on(subscription, today)
    if status not in allowed:
        raise ConflictError(
            f"That is not possible for a membership that is {status}.", code="invalid_transition"
        )
    return status


OPEN = (Status.SCHEDULED, Status.ACTIVE, Status.FROZEN, Status.SUSPENDED)


def _record(session, member, actor, event: str, subscription: Subscription, reason=None) -> None:
    detail = f"{subscription.plan_name}, {subscription.start_date} to {subscription.end_date}"
    members.record(session, member, actor, event, detail=detail, reason=reason)


def _later(session: Session, subscription: Subscription) -> list[Subscription]:
    """Live subscriptions queued after this one."""
    return list(
        session.scalars(
            select(Subscription).where(
                Subscription.member_id == subscription.member_id,
                Subscription.tenant_id == subscription.tenant_id,
                Subscription.ended_as.is_(None),
                Subscription.start_date > subscription.end_date,
            )
        )
    )


def _move_end(session: Session, subscription: Subscription, days: int) -> None:
    """Lengthens (or shortens) a subscription, moving whatever is queued behind it along."""
    shift = dt.timedelta(days=days)
    for queued in _later(session, subscription):
        queued.start_date += shift
        queued.end_date += shift
        queued.sold_end_date += shift
        for freeze in queued.freezes:
            freeze.start_date += shift
            freeze.end_date += shift
    subscription.end_date += shift


# --- selling -----------------------------------------------------------------------------


def _sellable_plan(session: Session, member: Member, plan_id: uuid.UUID) -> MembershipPlan:
    if member.status in (MemberStatus.SUSPENDED, MemberStatus.ARCHIVED):
        raise ConflictError(
            f"A {member.status} member cannot take a membership.", code="member_not_eligible"
        )
    plan = get_plan(session, member.tenant_id, plan_id)
    if not plan.is_active:
        raise ConflictError("That plan is no longer sold.", code="plan_inactive")
    if plan.branch_ids and member.home_branch_id not in plan.branch_ids:
        raise ConflictError(
            "That plan is not sold for the member's home branch.", code="plan_not_at_branch"
        )
    return plan


def _new_subscription(
    member: Member,
    tenant: Tenant,
    plan: MembershipPlan,
    start: dt.date,
    price: Decimal | None,
    may_override: bool,
    kind: SubscriptionKind,
    previous: Subscription | None,
) -> Subscription:
    if price is not None and price != plan.price and not may_override:
        raise ForbiddenError("Only an owner or admin can change the price.")
    end = rules.period_end(start, plan.duration_value, plan.duration_unit)
    return Subscription(
        tenant_id=member.tenant_id,
        member_id=member.id,
        plan_id=plan.id,
        previous_id=previous.id if previous else None,
        kind=kind,
        plan_name=plan.name,
        duration_value=plan.duration_value,
        duration_unit=plan.duration_unit,
        benefits=list(plan.benefits),
        branch_ids=list(plan.branch_ids),
        freeze_days_allowed=plan.freeze_days_allowed,
        list_price=plan.price,
        price=plan.price if price is None else price,
        currency=tenant.currency,
        start_date=start,
        end_date=end,
        sold_end_date=end,
        freezes=[],
    )


def _activate_member(session: Session, member: Member, actor) -> None:
    """Buying a membership makes a prospect or lapsed member active."""
    if member.status != MemberStatus.ACTIVE:
        members.record(
            session,
            member,
            actor,
            "status_changed",
            from_status=member.status,
            to_status=MemberStatus.ACTIVE,
        )
        member.status = MemberStatus.ACTIVE


def subscribe(
    session: Session,
    member: Member,
    actor,
    plan_id: uuid.UUID,
    *,
    start_date: dt.date | None,
    price: Decimal | None,
    is_senior: bool,
) -> Subscription:
    """First purchase or renewal. By default it follows on from the current membership."""
    tenant = _lock(session, member)
    today = members.today(tenant)
    plan = _sellable_plan(session, member, plan_id)
    existing = list_subscriptions(session, member)
    live = [s for s in existing if not s.ended_as]

    latest_end = max((s.end_date for s in live), default=None)
    start = start_date or (latest_end + ONE_DAY if latest_end and latest_end >= today else today)
    if start < today and not is_senior:
        raise ForbiddenError("Only an owner or admin can start a membership in the past.")
    queued_start = latest_end + ONE_DAY if latest_end else today
    if not today - MAX_BACKDATE <= start <= max(today + MAX_ADVANCE, queued_start):
        raise AppError("The start date is not plausible.", code="invalid_start_date")
    end = rules.period_end(start, plan.duration_value, plan.duration_unit)
    if any(s.start_date <= end and start <= s.end_date for s in live):
        raise ConflictError(
            "The member already has a membership for those dates.",
            code="overlapping_subscription",
        )

    before = [s for s in existing if s.end_date < start]
    previous = max(before, key=lambda s: s.end_date, default=None)
    kind = SubscriptionKind.RENEWAL if existing else SubscriptionKind.NEW
    subscription = _new_subscription(member, tenant, plan, start, price, is_senior, kind, previous)
    session.add(subscription)
    session.flush()
    event = "membership_renewed" if existing else "membership_started"
    _record(session, member, actor, event, subscription)
    _activate_member(session, member, actor)
    billing.invoice_sale(session, tenant, member, actor, subscription)
    session.commit()
    return subscription


def change_plan(
    session: Session,
    member: Member,
    actor,
    subscription_id: uuid.UUID,
    plan_id: uuid.UUID,
    *,
    price: Decimal | None,
    is_senior: bool,
) -> Subscription:
    """Upgrade or downgrade from today. Credit for unused days is a billing matter."""
    tenant = _lock(session, member)
    today = members.today(tenant)
    current = _find(session, member, subscription_id)
    _require(current, today, Status.ACTIVE, Status.FROZEN)
    if _later(session, current):
        raise ConflictError("Cancel the queued renewal first.", code="renewal_queued")
    plan = _sellable_plan(session, member, plan_id)
    if plan.id == current.plan_id:
        raise ConflictError("The member is already on that plan.", code="same_plan")

    current.ended_on, current.ended_as = today, EndedAs.CHANGED
    session.flush()  # the old period must stop blocking before the new one is inserted
    subscription = _new_subscription(
        member, tenant, plan, today, price, is_senior, SubscriptionKind.CHANGE, current
    )
    session.add(subscription)
    session.flush()
    _record(session, member, actor, "membership_changed", subscription)
    _activate_member(session, member, actor)
    billing.invoice_sale(session, tenant, member, actor, subscription)
    session.commit()
    return subscription


# --- lifecycle ---------------------------------------------------------------------------


def freeze(
    session: Session,
    member: Member,
    actor,
    subscription_id: uuid.UUID,
    start: dt.date,
    end: dt.date,
    reason: str | None,
) -> Subscription:
    """A pause the member asks for. The end date moves out by the same number of days."""
    tenant = _lock(session, member)
    today = members.today(tenant)
    subscription = _find(session, member, subscription_id)
    _require(subscription, today, Status.SCHEDULED, Status.ACTIVE)
    if rules.pending_freeze(subscription, today):
        raise ConflictError("A freeze is already planned.", code="freeze_exists")
    earliest = max(today, subscription.start_date)
    if not earliest <= start <= end <= subscription.end_date:
        raise AppError(
            "A freeze starts today or later and lies within the membership.", code="invalid_freeze"
        )
    days = (end - start).days + 1
    used = sum((f.end_date - f.start_date).days + 1 for f in subscription.freezes)
    if used + days > subscription.freeze_days_allowed:
        raise ConflictError(
            f"This membership allows {subscription.freeze_days_allowed} frozen days; "
            f"{used} are used.",
            code="freeze_limit",
        )
    _move_end(session, subscription, days)
    subscription.freezes.append(
        Freeze(tenant_id=member.tenant_id, start_date=start, end_date=end, reason=reason)
    )
    _record(session, member, actor, "membership_frozen", subscription, reason)
    session.commit()
    return subscription


def unfreeze(session: Session, member: Member, actor, subscription_id: uuid.UUID) -> Subscription:
    """Ends a running freeze today, or withdraws one that has not started."""
    tenant = _lock(session, member)
    today = members.today(tenant)
    subscription = _find(session, member, subscription_id)
    _require(subscription, today, *OPEN)
    pending = rules.pending_freeze(subscription, today)
    if pending is None:
        raise ConflictError("There is no freeze to end.", code="not_frozen")
    if pending.start_date >= today:
        unused = (pending.end_date - pending.start_date).days + 1
        subscription.freezes.remove(pending)
    else:
        unused = (pending.end_date - today).days + 1
        pending.end_date = today - ONE_DAY
    _move_end(session, subscription, -unused)
    _record(session, member, actor, "membership_unfrozen", subscription)
    session.commit()
    return subscription


def extend(
    session: Session,
    member: Member,
    actor,
    subscription_id: uuid.UUID,
    days: int,
    reason: str,
) -> Subscription:
    """Goodwill or compensation, for example after the gym was closed."""
    tenant = _lock(session, member)
    subscription = _find(session, member, subscription_id)
    status = _require(subscription, members.today(tenant), *OPEN, Status.EXPIRED)
    # Extending an old period would push the member's newer memberships into the future.
    if status == Status.EXPIRED and _later(session, subscription):
        raise ConflictError("Extend the member's latest membership instead.", code="superseded")
    _move_end(session, subscription, days)
    _record(session, member, actor, "membership_extended", subscription, reason)
    session.commit()
    return subscription


def cancel(
    session: Session, member: Member, actor, subscription_id: uuid.UUID, reason: str
) -> Subscription:
    """Access stops today. Refunds are a billing matter."""
    tenant = _lock(session, member)
    today = members.today(tenant)
    subscription = _find(session, member, subscription_id)
    _require(subscription, today, *OPEN)
    subscription.ended_on, subscription.ended_as = today, EndedAs.CANCELLED
    _record(session, member, actor, "membership_cancelled", subscription, reason)
    if subscription.start_date > today:
        billing.void_unused_sale(session, tenant, member, actor, subscription)
    session.commit()
    return subscription


def suspend(
    session: Session, member: Member, actor, subscription_id: uuid.UUID, reason: str
) -> Subscription:
    """Withholds access. Unlike a freeze, the end date does not move."""
    tenant = _lock(session, member)
    today = members.today(tenant)
    subscription = _find(session, member, subscription_id)
    _require(subscription, today, Status.SCHEDULED, Status.ACTIVE, Status.FROZEN)
    subscription.suspended_on = today
    _record(session, member, actor, "membership_suspended", subscription, reason)
    session.commit()
    return subscription


def resume(session: Session, member: Member, actor, subscription_id: uuid.UUID) -> Subscription:
    tenant = _lock(session, member)
    subscription = _find(session, member, subscription_id)
    _require(subscription, members.today(tenant), Status.SUSPENDED)
    subscription.suspended_on = None
    _record(session, member, actor, "membership_resumed", subscription)
    session.commit()
    return subscription


# --- renewals and expiry -----------------------------------------------------------------


def renewals(
    session: Session,
    tenant: Tenant,
    scope: members.Scope,
    *,
    overdue: bool,
    days: int,
    branch_id: uuid.UUID | None,
    page: int,
    page_size: int,
) -> tuple[list[tuple[Subscription, Member]], int]:
    """Members whose last membership is about to end, or ended without a successor.

    Computed on request. Automatic reminders (Sprint 11) should run this daily.
    """
    today = members.today(tenant)
    later = aliased(Subscription)
    window = dt.timedelta(days=days)
    first, last = (today - window, today - ONE_DAY) if overdue else (today, today + window)
    query = (
        select(Subscription, Member)
        .join(Member, Member.id == Subscription.member_id)
        .where(
            Subscription.tenant_id == tenant.id,
            Subscription.ended_as.is_(None),
            Subscription.end_date.between(first, last),
            Member.status != MemberStatus.ARCHIVED,
            ~select(later.id)
            .where(
                later.member_id == Subscription.member_id,
                later.ended_as.is_(None),
                later.end_date > Subscription.end_date,
            )
            .exists(),
        )
    )
    if scope is not None:
        query = query.where(Member.home_branch_id.in_(scope))
    if branch_id:
        query = query.where(Member.home_branch_id == branch_id)
    total = session.scalar(select(func.count()).select_from(query.subquery()))
    order = Subscription.end_date.desc() if overdue else Subscription.end_date.asc()
    rows = session.execute(
        query.order_by(order, Member.member_number).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return [(subscription, member) for subscription, member in rows], total
