"""Class types, scheduling, bookings, the waitlist and class attendance.

Every write holds the gym lock, so places, limits and double-booking checks cannot race.
"""

import datetime as dt
import uuid
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, ConflictError, ForbiddenError, NotFoundError
from app.modules.access.models import TenantMembership
from app.modules.access.permissions import Permission
from app.modules.access.service import TenantContext
from app.modules.classes.models import (
    HOLDS_PLACE,
    Booking,
    BookingStatus,
    ClassSession,
    ClassSettings,
    ClassType,
    SessionStatus,
)
from app.modules.configuration import service as configuration
from app.modules.configuration.models import LookupCategory
from app.modules.identity.service import now
from app.modules.members import service as members
from app.modules.members.models import Member
from app.modules.memberships import rules
from app.modules.memberships import service as memberships
from app.modules.staff import service as staff
from app.modules.tenants import service as tenants
from app.modules.tenants.models import Branch, Tenant

DEFAULT_SETTINGS = {
    "booking_days_ahead": 14,
    "cancel_cutoff_minutes": 120,
    "max_upcoming": 10,
    "max_per_day": 2,
    "waitlist_size": 20,
}
MAX_REPEAT = dt.timedelta(days=366)
MAX_SCHEDULE_AHEAD = dt.timedelta(days=366)
# Attendance can be marked from shortly before the start; later corrections need a manager.
MARK_EARLY = dt.timedelta(minutes=30)
MARK_LATE = dt.timedelta(days=7)
LIVE = (BookingStatus.BOOKED, BookingStatus.WAITLISTED, BookingStatus.ATTENDED)


def _lock(session: Session, tenant_id: uuid.UUID) -> Tenant:
    return tenants.get_tenant(session, tenant_id, lock=True)


def zone(tenant: Tenant, branch: Branch) -> ZoneInfo:
    return ZoneInfo(branch.timezone or tenant.timezone)


def moment(tenant: Tenant, branch: Branch, date: dt.date, minute: int) -> dt.datetime:
    midnight = dt.datetime.combine(date, dt.time(), tzinfo=zone(tenant, branch))
    return midnight + dt.timedelta(minutes=minute)


def today_at(tenant: Tenant, branch: Branch) -> dt.date:
    return now().astimezone(zone(tenant, branch)).date()


# --- settings and types ------------------------------------------------------------------


def get_settings(session: Session, tenant_id: uuid.UUID) -> dict:
    row = session.get(ClassSettings, tenant_id)
    if row is None:
        return dict(DEFAULT_SETTINGS)
    return {name: getattr(row, name) for name in DEFAULT_SETTINGS}


def save_settings(session: Session, tenant_id: uuid.UUID, values: dict) -> None:
    _lock(session, tenant_id)
    row = session.get(ClassSettings, tenant_id)
    if row is None:
        row = ClassSettings(tenant_id=tenant_id)
        session.add(row)
    for name, value in values.items():
        setattr(row, name, value)
    session.commit()


def list_types(session: Session, tenant_id: uuid.UUID) -> list[ClassType]:
    query = select(ClassType).where(ClassType.tenant_id == tenant_id)
    return list(session.scalars(query.order_by(func.lower(ClassType.name))))


def get_type(session: Session, tenant_id: uuid.UUID, type_id: uuid.UUID) -> ClassType:
    found = session.scalars(
        select(ClassType).where(ClassType.tenant_id == tenant_id, ClassType.id == type_id)
    ).one_or_none()
    if found is None:
        raise NotFoundError("Class type not found.")
    return found


def save_type(
    session: Session, tenant_id: uuid.UUID, type_id: uuid.UUID | None, values: dict
) -> ClassType:
    """Creates when `type_id` is None. Sessions already scheduled keep their time and capacity."""
    _lock(session, tenant_id)
    found = get_type(session, tenant_id, type_id) if type_id else ClassType(tenant_id=tenant_id)
    category = values.get("category_id")
    if category and category != found.category_id:
        active = configuration.list_lookups(
            session, tenant_id, LookupCategory.CLASS_CATEGORY, include_inactive=False
        )
        if category not in {v.id for v in active}:
            raise AppError("Unknown class category.", code="unknown_category")
    try:
        with session.begin_nested():
            for name, value in values.items():
                setattr(found, name, value)
            session.add(found)
    except IntegrityError as error:
        if error.orig.diag.constraint_name != "uq_class_types_tenant_id_name":
            raise
        raise ConflictError("A class with that name already exists.", code="name_taken") from error
    session.commit()
    return found


# --- sessions ----------------------------------------------------------------------------


def get_session_(session: Session, tenant_id: uuid.UUID, session_id: uuid.UUID) -> ClassSession:
    found = session.scalars(
        select(ClassSession)
        .where(ClassSession.tenant_id == tenant_id, ClassSession.id == session_id)
        .execution_options(populate_existing=True)
    ).one_or_none()
    if found is None:
        raise NotFoundError("Class not found.")
    return found


def visible_session(
    session: Session,
    context: TenantContext,
    session_id: uuid.UUID,
    permission: Permission,
) -> ClassSession:
    """404 unless the person may see the class; 403 if they may see it but not do this.
    A trainer sees their own classes."""
    found = get_session_(session, context.tenant.id, session_id)
    own = found.trainer_id == context.membership.id and context.has(
        Permission.CLASS_ATTEND_OWN, found.branch_id
    )
    if not (own or context.has(Permission.CLASS_READ, found.branch_id)):
        raise NotFoundError("Class not found.")
    if permission == Permission.CLASS_ATTEND_OWN:
        if not (own or context.has(Permission.CLASS_BOOK, found.branch_id)):
            raise ForbiddenError("You do not have permission to do this.")
    elif not context.has(permission, found.branch_id):
        raise ForbiddenError("You do not have permission to do this.")
    return found


def list_sessions(
    session: Session,
    tenant_id: uuid.UUID,
    *,
    first: dt.date,
    last: dt.date,
    branch_id: uuid.UUID | None = None,
    trainer_id: uuid.UUID | None = None,
) -> list[ClassSession]:
    query = select(ClassSession).where(
        ClassSession.tenant_id == tenant_id, ClassSession.date.between(first, last)
    )
    if branch_id:
        query = query.where(ClassSession.branch_id == branch_id)
    if trainer_id:
        query = query.where(ClassSession.trainer_id == trainer_id)
    query = query.order_by(ClassSession.date, ClassSession.starts_minute, ClassSession.id)
    return list(session.scalars(query))


def _require_trainer(
    session: Session, tenant_id: uuid.UUID, trainer_id: uuid.UUID, branch_id: uuid.UUID
) -> TenantMembership:
    trainer = staff.get_staff(session, tenant_id, trainer_id, None)
    profile = staff.profiles(session, [trainer.id]).get(trainer.id)
    if not staff.can_train(trainer, profile, branch_id):
        raise ConflictError(
            "That person is not an active trainer at this branch.", code="trainer_unavailable"
        )
    return trainer


def _clash(session: Session, candidate: ClassSession, date: dt.date) -> tuple[str, str] | None:
    """(code, message) if the trainer or room is taken at that time."""
    others = session.scalars(
        select(ClassSession).where(
            ClassSession.tenant_id == candidate.tenant_id,
            ClassSession.date == date,
            ClassSession.status == SessionStatus.SCHEDULED,
            ClassSession.starts_minute < candidate.ends_minute,
            ClassSession.ends_minute > candidate.starts_minute,
        )
    )
    for other in others:
        if other.id == candidate.id:
            continue
        if other.trainer_id == candidate.trainer_id:
            return "trainer_busy", "The trainer already has a class at that time."
        same_branch = other.branch_id == candidate.branch_id
        if same_branch and candidate.room and other.room:
            if candidate.room.lower() == other.room.lower():
                return "room_busy", "That room already has a class at that time."
    return None


def _closed(
    session: Session,
    tenant: Tenant,
    branch: Branch,
    date: dt.date,
    starts: int,
    ends: int,
) -> bool:
    hours = configuration.hours_on(session, tenant, branch, date)
    if hours.source == "not_configured":
        return False
    return not staff.within(hours.intervals, starts, ends)


def schedule(
    session: Session,
    tenant_id: uuid.UUID,
    branch_id: uuid.UUID,
    *,
    class_type_id: uuid.UUID,
    trainer_id: uuid.UUID,
    date: dt.date,
    starts_minute: int,
    capacity: int | None,
    room: str | None,
    repeat_until: dt.date | None,
) -> tuple[list[ClassSession], list[tuple[dt.date, str]]]:
    """One class, or one a week until a date. Returns what was created and the dates skipped."""
    tenant = _lock(session, tenant_id)
    branch = tenants.get_branch(session, tenant_id, branch_id)
    if branch.status != "active":
        raise ConflictError("That branch is not active.", code="branch_inactive")
    class_type = get_type(session, tenant_id, class_type_id)
    if not class_type.is_active:
        raise ConflictError("That class is no longer offered.", code="class_inactive")
    _require_trainer(session, tenant_id, trainer_id, branch_id)
    ends_minute = starts_minute + class_type.duration_minutes
    if ends_minute > 1440:
        raise AppError("A class cannot run past midnight.", code="invalid_time")
    today = today_at(tenant, branch)
    if moment(tenant, branch, date, starts_minute) <= now():
        raise AppError("A class is scheduled for the future.", code="in_the_past")
    if date > today + MAX_SCHEDULE_AHEAD:
        raise AppError("That date is too far ahead.", code="invalid_date")
    last = repeat_until or date
    if not date <= last <= date + MAX_REPEAT:
        raise AppError("Repeat for up to a year.", code="invalid_date")

    series_id = uuid.uuid4() if repeat_until else None
    created, skipped = [], []
    while date <= last:
        candidate = ClassSession(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            class_type_id=class_type.id,
            branch_id=branch_id,
            trainer_id=trainer_id,
            room=room,
            date=date,
            starts_minute=starts_minute,
            ends_minute=ends_minute,
            capacity=capacity or class_type.capacity,
            series_id=series_id,
            status=SessionStatus.SCHEDULED,
        )
        problem = _clash(session, candidate, date)
        if _closed(session, tenant, branch, date, starts_minute, ends_minute):
            problem = ("outside_hours", "The branch is closed at that time.")
        if problem:
            if not repeat_until:
                raise ConflictError(problem[1], code=problem[0])
            skipped.append((date, problem[1]))
        else:
            session.add(candidate)
            session.flush()
            created.append(candidate)
        date += dt.timedelta(days=7)
    if not created:
        raise ConflictError(skipped[0][1], code="nothing_scheduled")
    session.commit()
    return created, skipped


def _require_upcoming(tenant: Tenant, branch: Branch, found: ClassSession) -> None:
    if found.status == SessionStatus.CANCELLED:
        raise ConflictError("That class was cancelled.", code="class_cancelled")
    if moment(tenant, branch, found.date, found.ends_minute) <= now():
        raise ConflictError("That class is over.", code="class_over")


def update_session(
    session: Session, tenant_id: uuid.UUID, session_id: uuid.UUID, changes: dict
) -> ClassSession:
    """Trainer, room or places of one class. To move it, cancel and schedule again."""
    tenant = _lock(session, tenant_id)
    found = get_session_(session, tenant_id, session_id)
    branch = tenants.get_branch(session, tenant_id, found.branch_id)
    _require_upcoming(tenant, branch, found)
    if "trainer_id" in changes and changes["trainer_id"] != found.trainer_id:
        _require_trainer(session, tenant_id, changes["trainer_id"], found.branch_id)
    if "capacity" in changes and changes["capacity"] < _taken(session, found):
        raise ConflictError("More members than that are already booked.", code="below_booked")
    with session.no_autoflush:
        for name, value in changes.items():
            setattr(found, name, value)
        problem = _clash(session, found, found.date)
    if problem:
        session.rollback()
        raise ConflictError(problem[1], code=problem[0])
    session.flush()
    _promote(session, tenant, branch, found)
    session.commit()
    return found


def cancel_sessions(
    session: Session,
    tenant_id: uuid.UUID,
    session_id: uuid.UUID,
    reason: str,
    actor: members.Actor,
    *,
    later: bool,
) -> int:
    """This class, or with `later` it and the rest of its weekly series. Bookings are cancelled."""
    tenant = _lock(session, tenant_id)
    found = get_session_(session, tenant_id, session_id)
    branch = tenants.get_branch(session, tenant_id, found.branch_id)
    _require_upcoming(tenant, branch, found)
    targets = [found]
    if later and found.series_id:
        targets = session.scalars(
            select(ClassSession).where(
                ClassSession.tenant_id == tenant_id,
                ClassSession.series_id == found.series_id,
                ClassSession.date >= found.date,
                ClassSession.status == SessionStatus.SCHEDULED,
            )
        ).all()
    for target in targets:
        target.status, target.cancel_reason = SessionStatus.CANCELLED, reason
        for booking in bookings(session, target):
            if booking.status in (BookingStatus.BOOKED, BookingStatus.WAITLISTED):
                _mark_cancelled(booking, actor, "The class was cancelled.")
    session.commit()
    return len(targets)


def warnings(
    session: Session,
    tenant: Tenant,
    branch: Branch,
    found: ClassSession,
    trainer: TenantMembership,
) -> list[str]:
    """What changed since the class was scheduled, or is unusual but allowed."""
    if found.status == SessionStatus.CANCELLED:
        return []
    result = []
    profile = staff.profiles(session, [trainer.id]).get(trainer.id)
    if not staff.can_train(trainer, profile, branch.id):
        result.append("trainer unavailable")
    if _closed(session, tenant, branch, found.date, found.starts_minute, found.ends_minute):
        result.append("branch is closed at this time")
    shifts = staff.shifts_of(session, trainer.id)
    if shifts:
        day = [
            (s.starts_minute, s.ends_minute)
            for s in shifts
            if s.branch_id == branch.id and s.weekday == found.date.weekday()
        ]
        if not staff.within(day, found.starts_minute, found.ends_minute):
            result.append("outside the trainer's working hours")
    return result


# --- bookings ----------------------------------------------------------------------------


def bookings(session: Session, found: ClassSession) -> list[Booking]:
    return list(
        session.scalars(
            select(Booking)
            .where(Booking.session_id == found.id)
            .order_by(Booking.queued_at, Booking.id)
            .execution_options(populate_existing=True)
        )
    )


def counts(session: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, tuple[int, int]]:
    """(places taken, waiting) per session."""
    rows = session.execute(
        select(Booking.session_id, Booking.status, func.count())
        .where(Booking.session_id.in_(ids))
        .group_by(Booking.session_id, Booking.status)
    )
    result = {i: (0, 0) for i in ids}
    for session_id, status, number in rows:
        taken, waiting = result[session_id]
        if status in HOLDS_PLACE:
            taken += number
        elif status == BookingStatus.WAITLISTED:
            waiting += number
        result[session_id] = (taken, waiting)
    return result


def _taken(session: Session, found: ClassSession) -> int:
    return counts(session, [found.id])[found.id][0]


def refusal(
    session: Session, tenant: Tenant, branch: Branch, found: ClassSession, member: Member
) -> str | None:
    """Why the member's status or membership does not allow this class, if it does not."""
    today = today_at(tenant, branch)
    grace = 0
    if found.date == today:
        grace = configuration.effective_policy(session, tenant.id, branch.id)[
            "membership_grace_days"
        ]
    entitled, reason, subscription = rules.entitlement(
        member.status,
        memberships.list_subscriptions(session, member),
        max(found.date, today),
        grace,
    )
    if not entitled:
        return reason
    if subscription.branch_ids and branch.id not in subscription.branch_ids:
        return "The membership is not valid at this branch."
    return None


@dataclass(frozen=True)
class _Held:
    booking: Booking
    session: ClassSession


def _held(session: Session, member: Member, first: dt.date) -> list[_Held]:
    rows = session.execute(
        select(Booking, ClassSession)
        .join(ClassSession, ClassSession.id == Booking.session_id)
        .where(
            Booking.member_id == member.id,
            Booking.status.in_(LIVE),
            ClassSession.status == SessionStatus.SCHEDULED,
            ClassSession.date >= first,
        )
    )
    return [_Held(b, s) for b, s in rows]


def book(
    session: Session,
    tenant_id: uuid.UUID,
    session_id: uuid.UUID,
    member_id: uuid.UUID,
    actor: members.Actor,
    *,
    preview: bool = False,
) -> Booking:
    """Takes a place, or joins the waitlist when the class is full. With `preview`, applies
    every rule and returns what would happen, saving nothing."""
    tenant = _lock(session, tenant_id)
    found = get_session_(session, tenant_id, session_id)
    branch = tenants.get_branch(session, tenant_id, found.branch_id)
    _require_upcoming(tenant, branch, found)
    member = members.get_member(session, tenant_id, member_id, None, lock=True)
    settings = get_settings(session, tenant_id)
    today = today_at(tenant, branch)
    if found.date > today + dt.timedelta(days=settings["booking_days_ahead"]):
        raise ConflictError(
            f"Booking opens {settings['booking_days_ahead']} days before a class.",
            code="booking_not_open",
        )
    if reason := refusal(session, tenant, branch, found, member):
        raise ConflictError(reason, code="not_eligible")

    held = _held(session, member, today)
    if any(h.session.id == found.id for h in held):
        raise ConflictError("Already booked or waiting.", code="already_booked")
    same_day = [h for h in held if h.session.date == found.date]
    if any(
        h.session.starts_minute < found.ends_minute and h.session.ends_minute > found.starts_minute
        for h in same_day
    ):
        raise ConflictError(
            "The member has another class at that time.", code="overlapping_booking"
        )
    if len(same_day) >= settings["max_per_day"]:
        raise ConflictError(
            f"Limit of {settings['max_per_day']} classes a day reached.", code="daily_limit"
        )
    upcoming = [h for h in held if h.booking.status != BookingStatus.ATTENDED]
    if len(upcoming) >= settings["max_upcoming"]:
        raise ConflictError(
            f"Limit of {settings['max_upcoming']} upcoming bookings reached.",
            code="upcoming_limit",
        )

    taken, waiting = counts(session, [found.id])[found.id]
    status = BookingStatus.BOOKED
    if taken >= found.capacity:
        started = moment(tenant, branch, found.date, found.starts_minute) <= now()
        if started or waiting >= settings["waitlist_size"]:
            raise ConflictError("The class is full.", code="class_full")
        status = BookingStatus.WAITLISTED
    booking = Booking(
        tenant_id=tenant_id,
        session_id=found.id,
        member_id=member.id,
        status=status,
        queued_at=now(),
        booked_by_name=actor.name,
    )
    if preview:
        session.rollback()
        return booking
    session.add(booking)
    session.commit()
    return booking


def _promote(session: Session, tenant: Tenant, branch: Branch, found: ClassSession) -> None:
    """Fills free places from the waitlist, first come first served, until the class starts.
    Someone who may no longer attend is passed over and keeps their place in the queue."""
    if moment(tenant, branch, found.date, found.starts_minute) <= now():
        return
    free = found.capacity - _taken(session, found)
    for booking in bookings(session, found):
        if free <= 0:
            return
        if booking.status != BookingStatus.WAITLISTED:
            continue
        member = session.get_one(Member, booking.member_id)
        if refusal(session, tenant, branch, found, member):
            continue
        booking.status, booking.promoted_at = BookingStatus.BOOKED, now()
        session.flush()
        free -= 1


def get_booking(session: Session, tenant_id: uuid.UUID, booking_id: uuid.UUID) -> Booking:
    found = session.scalars(
        select(Booking)
        .where(Booking.tenant_id == tenant_id, Booking.id == booking_id)
        .execution_options(populate_existing=True)
    ).one_or_none()
    if found is None:
        raise NotFoundError("Booking not found.")
    return found


def _mark_cancelled(booking: Booking, actor: members.Actor, reason: str | None) -> None:
    booking.status = BookingStatus.CANCELLED
    booking.cancelled_at = now()
    booking.cancelled_by_name = actor.name
    booking.cancel_reason = reason


def cancel_booking(
    session: Session,
    tenant_id: uuid.UUID,
    booking_id: uuid.UUID,
    actor: members.Actor,
    reason: str | None,
    *,
    preview: bool = False,
) -> Booking:
    """Possible until the class starts. Inside the cut-off it is recorded as late."""
    tenant = _lock(session, tenant_id)
    booking = get_booking(session, tenant_id, booking_id)
    found = get_session_(session, tenant_id, booking.session_id)
    branch = tenants.get_branch(session, tenant_id, found.branch_id)
    if booking.status not in (BookingStatus.BOOKED, BookingStatus.WAITLISTED):
        raise ConflictError("That booking cannot be cancelled.", code="invalid_transition")
    starts = moment(tenant, branch, found.date, found.starts_minute)
    if starts <= now():
        raise ConflictError("The class has started.", code="class_started")
    cutoff = dt.timedelta(minutes=get_settings(session, tenant_id)["cancel_cutoff_minutes"])
    booking.late_cancel = booking.status == BookingStatus.BOOKED and now() > starts - cutoff
    if preview:
        session.expunge(booking)  # keep what it would be, save nothing
        session.rollback()
        return booking
    _mark_cancelled(booking, actor, reason)
    session.flush()
    _promote(session, tenant, branch, found)
    session.commit()
    return booking


def mark(
    session: Session,
    tenant_id: uuid.UUID,
    booking_id: uuid.UUID,
    status: BookingStatus,
    actor: members.Actor,
    *,
    may_correct_late: bool,
) -> Booking:
    """Attended, did not show, or back to booked."""
    tenant = _lock(session, tenant_id)
    booking = get_booking(session, tenant_id, booking_id)
    found = get_session_(session, tenant_id, booking.session_id)
    branch = tenants.get_branch(session, tenant_id, found.branch_id)
    if booking.status not in HOLDS_PLACE:
        raise ConflictError("That booking holds no place.", code="invalid_transition")
    if now() < moment(tenant, branch, found.date, found.starts_minute) - MARK_EARLY:
        raise ConflictError("It is too early to mark attendance.", code="too_early")
    over = moment(tenant, branch, found.date, found.ends_minute)
    if now() > over + MARK_LATE and not may_correct_late:
        raise ForbiddenError("Only an owner or admin can change attendance this long after.")
    booking.status = status
    booking.marked_at, booking.marked_by_name = now(), actor.name
    session.commit()
    return booking


def member_bookings(
    session: Session, member: Member, page: int, page_size: int
) -> tuple[list[tuple[Booking, ClassSession]], int]:
    where = (Booking.tenant_id == member.tenant_id, Booking.member_id == member.id)
    total = session.scalar(select(func.count()).select_from(Booking).where(*where))
    rows = session.execute(
        select(Booking, ClassSession)
        .join(ClassSession, ClassSession.id == Booking.session_id)
        .where(*where)
        .order_by(ClassSession.date.desc(), ClassSession.starts_minute.desc(), Booking.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return [(b, s) for b, s in rows], total
