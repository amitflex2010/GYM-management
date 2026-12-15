"""The member portal: a member's own information and what they may do with it.

Every route finds the member from the signed-in person, never from the address, so there is no
member id to change. The rules for booking and cancelling are the ones staff work under: these
routes call the same functions.
"""

import datetime as dt
import uuid
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from app.api.deps import DbSession, PageNumber, PageSize, require_in_any_branch
from app.api.v1 import billing as billing_api
from app.api.v1 import memberships as memberships_api
from app.api.v1 import workouts as workouts_api
from app.api.v1.billing_schemas import AccountOut
from app.api.v1.config_schemas import format_time
from app.api.v1.portal_schemas import (
    MyBookingOut,
    PortalBookingOut,
    PortalClassOut,
    PortalHomeOut,
    PortalMemberOut,
    PortalMessageOut,
    PortalTimetableOut,
    PortalVisitOut,
)
from app.api.v1.workout_schemas import MemberWorkoutsOut
from app.core.errors import NotFoundError
from app.core.responses import DataResponse, PageMeta, PageResponse
from app.modules.access import service as access
from app.modules.access.models import TenantMembership
from app.modules.access.permissions import Permission
from app.modules.attendance import service as attendance
from app.modules.attendance.models import Visit
from app.modules.classes import service as classes
from app.modules.classes.models import Booking, BookingStatus, ClassSession, SessionStatus
from app.modules.members import service as members
from app.modules.members.models import Member, MemberStatus
from app.modules.notifications.models import Notification, Status
from app.modules.tenants import service as tenants
from app.modules.tenants.models import BranchStatus

router = APIRouter(prefix="/tenants/{tenant_id}/portal", tags=["member portal"])

Self = Annotated[access.TenantContext, require_in_any_branch(Permission.PORTAL_SELF)]

WAITING = (BookingStatus.BOOKED, BookingStatus.WAITLISTED)


def _me(db: DbSession, context: access.TenantContext) -> Member:
    """The member record this sign-in belongs to. Anyone else, or an archived member, gets 404."""
    member = db.scalars(
        select(Member).where(
            Member.tenant_id == context.tenant.id,
            Member.membership_id == context.membership.id,
            Member.status != MemberStatus.ARCHIVED,
        )
    ).one_or_none()
    if member is None:
        raise NotFoundError("No member record belongs to this sign-in.", code="not_a_member")
    return member


def _actor(context: access.TenantContext, member: Member) -> members.Actor:
    return members.Actor(context.user.id, member.full_name)


def _bookings_out(
    db: DbSession, context: access.TenantContext, rows: list[tuple[Booking, ClassSession]]
) -> list[PortalBookingOut]:
    tenant_id = context.tenant.id
    names = {t.id: t.name for t in classes.list_types(db, tenant_id)}
    branches = {b.id: b.name for b in tenants.list_branches(db, tenant_id, None)}
    return [
        PortalBookingOut(
            id=booking.id,
            session_id=item.id,
            name=names[item.class_type_id],
            branch_name=branches[item.branch_id],
            date=item.date,
            starts=format_time(item.starts_minute),
            ends=format_time(item.ends_minute),
            status=booking.status,
            late_cancel=booking.late_cancel,
        )
        for booking, item in rows
    ]


def _upcoming(db: DbSession, member: Member, today: dt.date, limit: int):
    return db.execute(
        select(Booking, ClassSession)
        .join(ClassSession, ClassSession.id == Booking.session_id)
        .where(
            Booking.member_id == member.id,
            Booking.status.in_(WAITING),
            ClassSession.status == SessionStatus.SCHEDULED,
            ClassSession.date >= today,
        )
        .order_by(ClassSession.date, ClassSession.starts_minute, Booking.id)
        .limit(limit)
    ).all()


# --- home --------------------------------------------------------------------------------


@router.get("", response_model=DataResponse[PortalHomeOut])
def home(context: Self, db: DbSession):
    member = _me(db, context)
    tenant = context.tenant
    today = members.today(tenant)
    book = billing_api.account_of(db, context, member).data
    visits = select(Visit).where(Visit.member_id == member.id, Visit.cancelled_at.is_(None))
    recent = db.scalar(
        select(func.count()).select_from(
            visits.where(Visit.visit_date >= today - dt.timedelta(days=29)).subquery()
        )
    )
    last = db.scalar(
        select(func.max(Visit.checked_in_at)).where(
            Visit.member_id == member.id, Visit.cancelled_at.is_(None)
        )
    )
    branch = tenants.get_branch(db, tenant.id, member.home_branch_id)
    return DataResponse(
        data=PortalHomeOut(
            today=today,
            member=PortalMemberOut(
                id=member.id,
                code=member.code,
                full_name=member.full_name,
                status=member.status,
                joined_on=member.joined_on,
                home_branch_name=branch.name,
                phone=member.phone,
                email=member.email,
            ),
            membership=memberships_api.membership_view(db, context, member),
            currency=book.currency,
            outstanding=book.outstanding,
            credit=book.credit,
            upcoming=_bookings_out(
                db, context, [(b, s) for b, s in _upcoming(db, member, today, 3)]
            ),
            visits_last_30_days=recent,
            last_visit=last,
        )
    )


# --- money -------------------------------------------------------------------------------


@router.get("/billing", response_model=DataResponse[AccountOut])
def billing(context: Self, db: DbSession):
    return billing_api.account_of(db, context, _me(db, context))


# --- visits ------------------------------------------------------------------------------


@router.get("/visits", response_model=PageResponse[PortalVisitOut])
def visits(context: Self, db: DbSession, page: PageNumber = 1, page_size: PageSize = 20):
    member = _me(db, context)
    tenant = context.tenant
    where = (Visit.member_id == member.id, Visit.cancelled_at.is_(None))
    total = db.scalar(select(func.count()).select_from(Visit).where(*where))
    rows = db.scalars(
        select(Visit)
        .where(*where)
        .order_by(Visit.checked_in_at.desc(), Visit.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    branches = {b.id: b for b in tenants.list_branches(db, tenant.id, None)}
    data = []
    for visit in rows:
        branch = branches[visit.branch_id]
        clock = attendance.zone(tenant, branch)
        left = visit.checked_out_at
        data.append(
            PortalVisitOut(
                id=visit.id,
                branch_name=branch.name,
                visit_date=visit.visit_date,
                in_time=f"{visit.checked_in_at.astimezone(clock):%H:%M}",
                out_time=f"{left.astimezone(clock):%H:%M}" if left else None,
                duration_minutes=int((left - visit.checked_in_at).total_seconds() // 60)
                if left
                else None,
            )
        )
    return PageResponse(data=data, meta=PageMeta(page=page, page_size=page_size, total=total))


# --- classes -----------------------------------------------------------------------------


def _classes_out(
    db: DbSession, context: access.TenantContext, member: Member, found: list[ClassSession]
) -> list[PortalClassOut]:
    tenant = context.tenant
    names = {t.id: t.name for t in classes.list_types(db, tenant.id)}
    branches = {b.id: b for b in tenants.list_branches(db, tenant.id, None)}
    trainers = {i: db.get_one(TenantMembership, i).full_name for i in {s.trainer_id for s in found}}
    numbers = classes.counts(db, [s.id for s in found])
    mine = {
        b.session_id: b
        for b in db.scalars(
            select(Booking).where(
                Booking.member_id == member.id,
                Booking.session_id.in_([s.id for s in found]),
                Booking.status.in_(WAITING),
            )
        )
    }
    ahead = classes.get_settings(db, tenant.id)["booking_days_ahead"]
    result = []
    for item in found:
        branch = branches[item.branch_id]
        booked, waiting = numbers[item.id]
        held = mine.get(item.id)
        problem = None
        if not held:
            if item.date > classes.today_at(tenant, branch) + dt.timedelta(days=ahead):
                problem = f"Booking opens {ahead} days before a class."
            else:
                problem = classes.refusal(db, tenant, branch, item, member)
        result.append(
            PortalClassOut(
                id=item.id,
                name=names[item.class_type_id],
                branch_id=branch.id,
                branch_name=branch.name,
                trainer_name=trainers[item.trainer_id],
                room=item.room,
                date=item.date,
                starts=format_time(item.starts_minute),
                ends=format_time(item.ends_minute),
                capacity=item.capacity,
                booked=booked,
                waiting=waiting,
                mine=MyBookingOut(id=held.id, status=held.status) if held else None,
                problem=problem,
                full=booked >= item.capacity,
            )
        )
    return result


@router.get("/classes", response_model=DataResponse[PortalTimetableOut])
def timetable(
    context: Self,
    db: DbSession,
    first: dt.date | None = None,
    days: Annotated[int, Query(ge=1, le=31)] = 7,
    branch_id: uuid.UUID | None = None,
):
    member = _me(db, context)
    tenant = context.tenant
    branch = tenants.get_branch(db, tenant.id, branch_id or member.home_branch_id)
    first = first or classes.today_at(tenant, branch)
    found = []
    if branch.status == BranchStatus.ACTIVE:
        found = [
            s
            for s in classes.list_sessions(
                db,
                tenant.id,
                first=first,
                last=first + dt.timedelta(days=days - 1),
                branch_id=branch.id,
            )
            if s.status == SessionStatus.SCHEDULED
        ]
    settings = classes.get_settings(db, tenant.id)
    return DataResponse(
        data=PortalTimetableOut(
            branch_id=branch.id,
            branch_name=branch.name,
            booking_days_ahead=settings["booking_days_ahead"],
            cancel_cutoff_minutes=settings["cancel_cutoff_minutes"],
            classes=_classes_out(db, context, member, found),
        )
    )


@router.post(
    "/classes/{session_id}/bookings", status_code=201, response_model=DataResponse[PortalClassOut]
)
def book(session_id: uuid.UUID, context: Self, db: DbSession):
    """The same rules as at the front desk: membership, limits, overlaps, capacity, waitlist."""
    member = _me(db, context)
    classes.book(db, context.tenant.id, session_id, member.id, _actor(context, member))
    found = classes.get_session_(db, context.tenant.id, session_id)
    return DataResponse(data=_classes_out(db, context, member, [found])[0])


@router.post("/bookings/{booking_id}/cancel", response_model=DataResponse[PortalBookingOut])
def cancel(booking_id: uuid.UUID, context: Self, db: DbSession):
    member = _me(db, context)
    booking = classes.get_booking(db, context.tenant.id, booking_id)
    if booking.member_id != member.id:
        raise NotFoundError("Booking not found.")  # someone else's looks the same as none
    classes.cancel_booking(
        db, context.tenant.id, booking_id, _actor(context, member), "Cancelled by the member"
    )
    found = classes.get_session_(db, context.tenant.id, booking.session_id)
    booking = classes.get_booking(db, context.tenant.id, booking_id)
    return DataResponse(data=_bookings_out(db, context, [(booking, found)])[0])


@router.get("/bookings", response_model=PageResponse[PortalBookingOut])
def bookings(context: Self, db: DbSession, page: PageNumber = 1, page_size: PageSize = 20):
    member = _me(db, context)
    rows, total = classes.member_bookings(db, member, page, page_size)
    return PageResponse(
        data=_bookings_out(db, context, rows),
        meta=PageMeta(page=page, page_size=page_size, total=total),
    )


# --- workouts and messages ---------------------------------------------------------------


@router.get("/workouts", response_model=DataResponse[MemberWorkoutsOut])
def workouts(context: Self, db: DbSession):
    return DataResponse(data=workouts_api.workouts_of(db, context, _me(db, context)))


@router.get("/messages", response_model=PageResponse[PortalMessageOut])
def messages(context: Self, db: DbSession, page: PageNumber = 1, page_size: PageSize = 20):
    """What the gym has emailed to this member. Only what was actually sent."""
    member = _me(db, context)
    where = (Notification.member_id == member.id, Notification.status == Status.SENT)
    total = db.scalar(select(func.count()).select_from(Notification).where(*where))
    rows = db.scalars(
        select(Notification)
        .where(*where)
        .order_by(Notification.sent_at.desc(), Notification.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return PageResponse(
        data=[PortalMessageOut.model_validate(n) for n in rows],
        meta=PageMeta(page=page, page_size=page_size, total=total),
    )
