"""Check-in, check-out, attendance history and daily summaries.

`check_in` is the only way a visit is created; devices will call it too (ADR 7). It holds the gym
lock, so two requests for the same member cannot both record a visit.
"""

import datetime as dt
import uuid
from collections import Counter
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, ConflictError, ForbiddenError, NotFoundError
from app.modules.attendance.models import Source, Visit
from app.modules.configuration import service as configuration
from app.modules.identity.service import now
from app.modules.members import service as members
from app.modules.members.models import Member, MemberStatus
from app.modules.memberships import rules
from app.modules.memberships import service as memberships
from app.modules.memberships.models import Subscription
from app.modules.tenants import service as tenants
from app.modules.tenants.models import Branch, Tenant

# A check-out entered later than this would make the visit's length meaningless.
CHECKOUT_LIMIT = dt.timedelta(hours=24)
LOOKUP_LIMIT = 10


@dataclass(frozen=True)
class Eligibility:
    allowed: bool
    code: str  # ok, member_status, no_membership, wrong_branch, outside_hours
    reason: str
    subscription: Subscription | None = None
    # An owner or admin may still admit them, giving a reason.
    may_override: bool = True


def zone(tenant: Tenant, branch: Branch) -> ZoneInfo:
    return ZoneInfo(branch.timezone or tenant.timezone)


def is_open(hours: configuration.DayHours, minute: int) -> bool:
    """A gym that has not entered opening hours is not held to them."""
    if hours.source == "not_configured":
        return True
    return any(opens <= minute < closes for opens, closes in hours.intervals)


def eligibility(session: Session, tenant: Tenant, member: Member, branch: Branch) -> Eligibility:
    """May this member be checked in at this branch right now?"""
    if member.status in (MemberStatus.SUSPENDED, MemberStatus.ARCHIVED):
        return Eligibility(
            False, "member_status", f"The member is {member.status}.", may_override=False
        )
    moment = now().astimezone(zone(tenant, branch))
    policy = configuration.effective_policy(session, tenant.id, branch.id)
    entitled, reason, subscription = rules.entitlement(
        member.status,
        memberships.list_subscriptions(session, member),
        moment.date(),
        policy["membership_grace_days"],
    )
    if not entitled:
        return Eligibility(False, "no_membership", reason)
    if subscription.branch_ids and branch.id not in subscription.branch_ids:
        return Eligibility(False, "wrong_branch", "The membership is not valid at this branch.")
    if not policy["allow_checkin_outside_hours"]:
        hours = configuration.hours_on(session, tenant, branch, moment.date())
        if not is_open(hours, moment.hour * 60 + moment.minute):
            return Eligibility(False, "outside_hours", "The branch is closed at this time.")
    return Eligibility(True, "ok", reason, subscription)


def _open_branch(session: Session, tenant: Tenant, branch_id: uuid.UUID) -> Branch:
    branch = tenants.get_branch(session, tenant.id, branch_id)
    if branch.status != "active":
        raise ConflictError("That branch is not active.", code="branch_inactive")
    return branch


def check_in(
    session: Session,
    tenant_id: uuid.UUID,
    branch_id: uuid.UUID,
    member_id: uuid.UUID,
    actor: members.Actor,
    *,
    source: Source = Source.STAFF,
    override_reason: str | None = None,
    may_override: bool = False,
) -> tuple[Visit, bool]:
    """Returns the visit and whether it was already recorded (a repeat within the window)."""
    tenant = tenants.get_tenant(session, tenant_id, lock=True)
    branch = _open_branch(session, tenant, branch_id)
    # Members may train at other branches, so this is not limited to the branch's own.
    member = members.get_member(session, tenant.id, member_id, None, lock=True)
    moment = now()

    window = configuration.effective_policy(session, tenant.id, branch.id)[
        "duplicate_checkin_window_minutes"
    ]
    recent = session.scalars(
        select(Visit)
        .where(
            Visit.tenant_id == tenant.id,
            Visit.member_id == member.id,
            Visit.branch_id == branch.id,
            Visit.cancelled_at.is_(None),
            Visit.checked_out_at.is_(None),
            Visit.checked_in_at > moment - dt.timedelta(minutes=window),
        )
        .order_by(Visit.checked_in_at.desc())
        .limit(1)
    ).first()
    if recent:
        session.commit()  # releases the lock
        return recent, True

    result = eligibility(session, tenant, member, branch)
    if not result.allowed:
        if not (override_reason and result.may_override):
            raise ConflictError(result.reason, code=result.code)
        if not may_override:
            raise ForbiddenError("Only an owner or admin can admit this member.")

    visit = Visit(
        tenant_id=tenant.id,
        member_id=member.id,
        branch_id=branch.id,
        subscription_id=result.subscription.id if result.subscription else None,
        visit_date=moment.astimezone(zone(tenant, branch)).date(),
        checked_in_at=moment,
        source=source,
        checked_in_by=actor.user_id,
        checked_in_by_name=actor.name,
        override_reason=None if result.allowed else override_reason,
    )
    session.add(visit)
    session.commit()
    return visit, False


def get_visit(
    session: Session, tenant_id: uuid.UUID, visit_id: uuid.UUID, scope: members.Scope
) -> Visit:
    query = select(Visit).where(Visit.tenant_id == tenant_id, Visit.id == visit_id)
    if scope is not None:
        query = query.where(Visit.branch_id.in_(scope))
    visit = session.scalars(query.execution_options(populate_existing=True)).one_or_none()
    if visit is None:
        raise NotFoundError("Visit not found.")
    return visit


def _lock_visit(session: Session, visit: Visit) -> Visit:
    tenants.get_tenant(session, visit.tenant_id, lock=True)
    session.refresh(visit)
    if visit.cancelled_at:
        raise ConflictError("That check-in was cancelled.", code="visit_cancelled")
    return visit


def check_out(session: Session, visit: Visit) -> Visit:
    visit = _lock_visit(session, visit)
    if visit.checked_out_at:
        raise ConflictError("Already checked out.", code="already_checked_out")
    moment = now()
    if moment - visit.checked_in_at > CHECKOUT_LIMIT:
        raise ConflictError(
            "That visit is more than a day old and stays without a check-out.",
            code="checkout_too_late",
        )
    visit.checked_out_at = max(moment, visit.checked_in_at)
    session.commit()
    return visit


def cancel(session: Session, visit: Visit, reason: str, *, may_cancel_old: bool) -> Visit:
    """For a check-in made by mistake. It leaves all counts."""
    visit = _lock_visit(session, visit)
    tenant = tenants.get_tenant(session, visit.tenant_id)
    branch = tenants.get_branch(session, visit.tenant_id, visit.branch_id)
    if visit.visit_date != now().astimezone(zone(tenant, branch)).date() and not may_cancel_old:
        raise ForbiddenError("Only an owner or admin can cancel an earlier day's check-in.")
    visit.cancelled_at, visit.cancel_reason = now(), reason
    session.commit()
    return visit


# --- finding the person at the desk ------------------------------------------------------


def find_members(session: Session, tenant: Tenant, scope: members.Scope, term: str) -> list[Member]:
    """Staff search their own branches' members freely. Someone from another branch is found
    only by their exact member number or full phone number, so the desk cannot browse them."""
    found, _ = members.search(
        session,
        tenant,
        scope,
        query=term,
        status=None,
        branch_id=None,
        sort="name",
        descending=False,
        page=1,
        page_size=LOOKUP_LIMIT,
    )
    if scope is None:
        return found

    matches = []
    number = term.strip()[1:] if term.strip()[:1] in "Mm" else term.strip()
    if number.isdigit() and len(number) <= 9:
        matches.append(Member.member_number == int(number))
    try:
        matches.append(Member.phone == members.normalize_phone(term, tenant.country_code))
    except AppError:
        pass  # not a phone number
    for match in matches:
        other = session.scalars(
            select(Member).where(
                Member.tenant_id == tenant.id, Member.status != MemberStatus.ARCHIVED, match
            )
        ).one_or_none()
        if other and other not in found:
            found.insert(0, other)
    return found[:LOOKUP_LIMIT]


# --- history and summaries ---------------------------------------------------------------


def _visits(tenant_id: uuid.UUID, scope: members.Scope, branch_id: uuid.UUID | None) -> Select:
    query = select(Visit).where(Visit.tenant_id == tenant_id)
    if scope is not None:
        query = query.where(Visit.branch_id.in_(scope))
    if branch_id:
        query = query.where(Visit.branch_id == branch_id)
    return query


def history(
    session: Session,
    tenant_id: uuid.UUID,
    scope: members.Scope,
    *,
    branch_id: uuid.UUID | None = None,
    member_id: uuid.UUID | None = None,
    first: dt.date | None = None,
    last: dt.date | None = None,
    page: int,
    page_size: int,
) -> tuple[list[Visit], int]:
    """Newest first, cancelled check-ins included so that corrections stay visible."""
    query = _visits(tenant_id, scope, branch_id)
    if member_id:
        query = query.where(Visit.member_id == member_id)
    if first:
        query = query.where(Visit.visit_date >= first)
    if last:
        query = query.where(Visit.visit_date <= last)
    total = session.scalar(select(func.count()).select_from(query.subquery()))
    visits = session.scalars(
        query.order_by(Visit.checked_in_at.desc(), Visit.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(visits), total


def summary(
    session: Session,
    tenant: Tenant,
    scope: members.Scope,
    date: dt.date,
    branch_id: uuid.UUID | None,
) -> dict:
    """Counts for one day and the six before it, from the stored visits."""
    query = _visits(tenant.id, scope, branch_id).where(
        Visit.visit_date.between(date - dt.timedelta(days=6), date),
        Visit.cancelled_at.is_(None),
    )
    week = list(session.scalars(query))
    day = [v for v in week if v.visit_date == date]
    branches = {b.id: b for b in tenants.list_branches(session, tenant.id, scope)}
    by_branch = Counter(v.branch_id for v in day)
    by_hour = Counter(
        v.checked_in_at.astimezone(zone(tenant, branches[v.branch_id])).hour for v in day
    )
    by_day = Counter(v.visit_date for v in week)
    return {
        "date": date,
        "visits": len(day),
        "members": len({v.member_id for v in day}),
        "not_checked_out": sum(v.checked_out_at is None for v in day),
        "by_branch": [
            {"branch": branches[i].name, "visits": n} for i, n in by_branch.most_common()
        ],
        "by_hour": [{"hour": h, "visits": n} for h, n in sorted(by_hour.items())],
        "last_7_days": [
            {"date": d, "visits": by_day[d]}
            for d in (date - dt.timedelta(days=back) for back in range(6, -1, -1))
        ],
    }
