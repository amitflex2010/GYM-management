"""Which reminders are due now. Each has a key naming its occasion, so it is sent only once."""

import datetime as dt
import uuid
from dataclasses import dataclass

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.modules.billing import service as billing
from app.modules.classes import service as classes
from app.modules.classes.models import (
    Booking,
    BookingStatus,
    ClassSession,
    ClassType,
    SessionStatus,
)
from app.modules.members import service as members
from app.modules.members.models import Member, MemberStatus
from app.modules.memberships.models import Subscription
from app.modules.notifications.models import NotificationSettings, OptOut
from app.modules.tenants.models import Branch, Tenant

FOOTER = "\n\nTo stop these reminders, tell the front desk."
REMIND_WITHIN = dt.timedelta(hours=24)
CLASS_CANCELLED = "The class was cancelled."


@dataclass(frozen=True)
class Due:
    key: str
    member_id: uuid.UUID
    email: str
    subject: str
    body: str


def _reachable(session: Session, tenant: Tenant, ids: set[uuid.UUID]) -> dict[uuid.UUID, Member]:
    """Those of `ids` with an email address who have not been archived or opted out."""
    if not ids:
        return {}
    opted_out = select(OptOut.member_id).where(OptOut.tenant_id == tenant.id)
    query = select(Member).where(
        Member.tenant_id == tenant.id,
        Member.id.in_(ids),
        Member.email.is_not(None),
        Member.status != MemberStatus.ARCHIVED,
        Member.id.not_in(opted_out),
    )
    return {m.id: m for m in session.scalars(query)}


def _message(tenant: Tenant, member: Member, key: str, subject: str, text: str) -> Due:
    body = f"Hello {member.full_name},\n\n{text}\n\n{tenant.name}{FOOTER}"
    return Due(key, member.id, member.email, f"{tenant.name}: {subject}"[:200], body)


def membership_expiry(
    session: Session, tenant: Tenant, settings: NotificationSettings, now: dt.datetime
) -> list[Due]:
    today = members.today(tenant)
    days = sorted(settings.expiry_days)
    if not days:
        return []
    ending = session.scalars(
        select(Subscription).where(
            Subscription.tenant_id == tenant.id,
            Subscription.ended_as.is_(None),
            Subscription.suspended_on.is_(None),
            Subscription.start_date <= today,
            Subscription.end_date >= today,
            Subscription.end_date <= today + dt.timedelta(days=days[-1]),
        )
    ).all()
    # Someone who has already renewed needs no reminder.
    latest = dict(
        session.execute(
            select(Subscription.member_id, func.max(Subscription.end_date))
            .where(
                Subscription.tenant_id == tenant.id,
                Subscription.ended_as.is_(None),
                Subscription.member_id.in_([s.member_id for s in ending]),
            )
            .group_by(Subscription.member_id)
        ).all()
    )
    ending = [s for s in ending if latest[s.member_id] == s.end_date]
    people = _reachable(session, tenant, {s.member_id for s in ending})
    found = []
    for s in ending:
        if member := people.get(s.member_id):
            # The nearest configured point: a missed run does not lose the reminder.
            step = next(d for d in days if (s.end_date - today).days <= d)
            found.append(
                _message(
                    tenant,
                    member,
                    f"expiry:{s.id}:{s.end_date}:{step}",
                    "your membership is ending",
                    f"Your {s.plan_name} membership ends on {s.end_date:%d %B %Y}. "
                    "Renew at the front desk to keep your access.",
                )
            )
    return found


def payment_due(
    session: Session, tenant: Tenant, settings: NotificationSettings, now: dt.datetime
) -> list[Due]:
    today = members.today(tenant)
    owing = []
    for member_id, amount, since in billing.unpaid(session, tenant):
        overdue = (today - since).days - settings.payment_grace_days
        if overdue >= 0:
            owing.append((member_id, amount, since, overdue // settings.payment_repeat_days))
    people = _reachable(session, tenant, {o[0] for o in owing})
    return [
        _message(
            tenant,
            people[member_id],
            f"dues:{member_id}:{since}:{period}",
            "a payment is due",
            f"Your account shows {tenant.currency} {amount} unpaid since {since:%d %B %Y}. "
            "Please settle it at the front desk. If you have just paid, ignore this.",
        )
        for member_id, amount, since, period in owing
        if member_id in people
    ]


def class_updates(
    session: Session, tenant: Tenant, settings: NotificationSettings, now: dt.datetime
) -> list[Due]:
    """A reminder the day before, a place freed from the waitlist, and a cancelled class."""
    around = now.date()
    rows = session.execute(
        select(Booking, ClassSession, ClassType.name, Branch)
        .join(ClassSession, ClassSession.id == Booking.session_id)
        .join(ClassType, ClassType.id == ClassSession.class_type_id)
        .join(Branch, Branch.id == ClassSession.branch_id)
        .where(
            Booking.tenant_id == tenant.id,
            ClassSession.date >= around - dt.timedelta(days=1),
            or_(
                Booking.status == BookingStatus.BOOKED,
                (ClassSession.status == SessionStatus.CANCELLED)
                & (Booking.cancel_reason == CLASS_CANCELLED),
            ),
        )
    ).all()
    wanted = []
    for booking, found, name, branch in rows:
        starts = classes.moment(tenant, branch, found.date, found.starts_minute)
        if starts <= now:
            continue
        time = f"{found.starts_minute // 60:02d}:{found.starts_minute % 60:02d}"
        when = f"{name} at {branch.name} on {found.date:%d %B %Y} at {time}"
        if found.status == SessionStatus.CANCELLED:
            wanted.append(
                (booking, "cancelled", "a class was cancelled", f"{when} has been cancelled.")
            )
            continue
        if booking.promoted_at:
            text = f"A place came free and you are now booked into {when}."
            wanted.append((booking, "promoted", "you have a place", text))
        if starts - now <= REMIND_WITHIN:
            text = f"A reminder that you are booked into {when}."
            wanted.append((booking, "reminder", "your class is coming up", text))
    people = _reachable(session, tenant, {w[0].member_id for w in wanted})
    return [
        _message(tenant, people[b.member_id], f"class:{what}:{b.id}", subject, text)
        for b, what, subject, text in wanted
        if b.member_id in people
    ]
