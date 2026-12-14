"""Class types, the timetable, bookings and class attendance."""

import datetime as dt
import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import (
    DbSession,
    PageNumber,
    PageSize,
    require_gym_wide,
    require_in_any_branch,
)
from app.api.v1.class_schemas import (
    BookIn,
    BookingCandidateOut,
    BookingOut,
    CancelBookingIn,
    CancelSessionIn,
    MarkIn,
    MemberBookingOut,
    RosterOut,
    ScheduledOut,
    ScheduleIn,
    SessionOut,
    SessionPatchIn,
    SettingsBody,
    SkippedOut,
    TypeIn,
    TypeOut,
    TypePatchIn,
)
from app.api.v1.config_schemas import format_time
from app.core.errors import ForbiddenError, NotFoundError
from app.core.responses import DataResponse, PageMeta, PageResponse
from app.modules.access import service as access
from app.modules.access.models import TenantMembership
from app.modules.access.permissions import Permission
from app.modules.attendance import service as attendance
from app.modules.classes import service as classes
from app.modules.classes.models import Booking, BookingStatus, ClassSession
from app.modules.members import service as members
from app.modules.members.models import Member
from app.modules.tenants import service as tenants

router = APIRouter(prefix="/tenants/{tenant_id}", tags=["classes"])

# Trainers hold only `class:attend_own`; each route says what that lets them reach.
AnyStaff = Annotated[access.TenantContext, require_in_any_branch(Permission.TENANT_READ)]
Read = Annotated[access.TenantContext, require_in_any_branch(Permission.CLASS_READ)]
Manage = Annotated[access.TenantContext, require_in_any_branch(Permission.CLASS_MANAGE)]
ManageGym = Annotated[access.TenantContext, require_gym_wide(Permission.CLASS_MANAGE)]
Book = Annotated[access.TenantContext, require_in_any_branch(Permission.CLASS_BOOK)]
Trainer = Annotated[access.TenantContext, require_in_any_branch(Permission.CLASS_ATTEND_OWN)]


def _actor(context: access.TenantContext) -> members.Actor:
    return members.Actor(context.user.id, context.membership.full_name)


def _sessions_out(
    db: DbSession, context: access.TenantContext, found: list[ClassSession]
) -> list[SessionOut]:
    tenant = context.tenant
    names = {t.id: t.name for t in classes.list_types(db, tenant.id)}
    branches = {b.id: b for b in tenants.list_branches(db, tenant.id, None)}
    trainers = {s.trainer_id: db.get_one(TenantMembership, s.trainer_id) for s in found}
    numbers = classes.counts(db, [s.id for s in found])
    result = []
    for item in found:
        branch, trainer = branches[item.branch_id], trainers[item.trainer_id]
        booked, waiting = numbers[item.id]
        result.append(
            SessionOut(
                id=item.id,
                class_type_id=item.class_type_id,
                name=names[item.class_type_id],
                branch_id=branch.id,
                branch_name=branch.name,
                trainer_id=trainer.id,
                trainer_name=trainer.full_name,
                room=item.room,
                date=item.date,
                starts=format_time(item.starts_minute),
                ends=format_time(item.ends_minute),
                capacity=item.capacity,
                booked=booked,
                waiting=waiting,
                status=item.status,
                cancel_reason=item.cancel_reason,
                repeats=item.series_id is not None,
                warnings=classes.warnings(db, tenant, branch, item, trainer),
            )
        )
    return result


def _visible(
    db: DbSession,
    context: access.TenantContext,
    session_id: uuid.UUID,
    permission: Permission,
) -> ClassSession:
    """404 unless the person may see the class; 403 if they may see it but not do this.
    A trainer sees their own classes."""
    found = classes.get_session_(db, context.tenant.id, session_id)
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


def _require_branch(
    db: DbSession, context: access.TenantContext, branch_id: uuid.UUID, permission: Permission
) -> None:
    if not context.has(Permission.CLASS_READ, branch_id):
        raise NotFoundError("Branch not found.")
    tenants.get_branch(db, context.tenant.id, branch_id)
    if not context.has(permission, branch_id):
        raise ForbiddenError("You do not have permission to do this.")


# --- settings and types ------------------------------------------------------------------


@router.get("/classes/settings", response_model=DataResponse[SettingsBody])
def get_settings(context: Read, db: DbSession):
    return DataResponse(data=SettingsBody(**classes.get_settings(db, context.tenant.id)))


@router.put("/classes/settings", response_model=DataResponse[SettingsBody])
def save_settings(body: SettingsBody, context: ManageGym, db: DbSession):
    classes.save_settings(db, context.tenant.id, body.model_dump())
    return DataResponse(data=body)


@router.get("/class-types", response_model=DataResponse[list[TypeOut]])
def list_types(context: Read, db: DbSession):
    found = classes.list_types(db, context.tenant.id)
    return DataResponse(data=[TypeOut.model_validate(t) for t in found])


@router.post("/class-types", status_code=201, response_model=DataResponse[TypeOut])
def create_type(body: TypeIn, context: ManageGym, db: DbSession):
    found = classes.save_type(db, context.tenant.id, None, body.model_dump())
    return DataResponse(data=TypeOut.model_validate(found))


@router.patch("/class-types/{class_type_id}", response_model=DataResponse[TypeOut])
def update_type(class_type_id: uuid.UUID, body: TypePatchIn, context: ManageGym, db: DbSession):
    changes = body.model_dump(exclude_unset=True)
    found = classes.save_type(db, context.tenant.id, class_type_id, changes)
    return DataResponse(data=TypeOut.model_validate(found))


# --- the timetable -----------------------------------------------------------------------


@router.get("/branches/{branch_id}/class-sessions", response_model=DataResponse[list[SessionOut]])
def timetable(
    branch_id: uuid.UUID,
    context: Read,
    db: DbSession,
    first: dt.date | None = None,
    days: Annotated[int, Query(ge=1, le=62)] = 7,
):
    _require_branch(db, context, branch_id, Permission.CLASS_READ)
    branch = tenants.get_branch(db, context.tenant.id, branch_id)
    first = first or classes.today_at(context.tenant, branch)
    found = classes.list_sessions(
        db,
        context.tenant.id,
        first=first,
        last=first + dt.timedelta(days=days - 1),
        branch_id=branch_id,
    )
    return DataResponse(data=_sessions_out(db, context, found))


@router.get("/my/classes", response_model=DataResponse[list[SessionOut]])
def my_classes(context: Trainer, db: DbSession):
    """The signed-in trainer's classes: the past week and the next two."""
    today = members.today(context.tenant)
    found = classes.list_sessions(
        db,
        context.tenant.id,
        first=today - dt.timedelta(days=7),
        last=today + dt.timedelta(days=14),
        trainer_id=context.membership.id,
    )
    return DataResponse(data=_sessions_out(db, context, found))


@router.post(
    "/branches/{branch_id}/class-sessions",
    status_code=201,
    response_model=DataResponse[ScheduledOut],
)
def schedule(branch_id: uuid.UUID, body: ScheduleIn, context: Manage, db: DbSession):
    _require_branch(db, context, branch_id, Permission.CLASS_MANAGE)
    values = body.model_dump()
    del values["starts"]
    values["starts_minute"] = body.starts  # model_dump would format it as text
    created, skipped = classes.schedule(db, context.tenant.id, branch_id, **values)
    return DataResponse(
        data=ScheduledOut(
            created=_sessions_out(db, context, created),
            skipped=[SkippedOut(date=date, reason=reason) for date, reason in skipped],
        )
    )


@router.patch("/class-sessions/{session_id}", response_model=DataResponse[SessionOut])
def update_session(session_id: uuid.UUID, body: SessionPatchIn, context: Manage, db: DbSession):
    _visible(db, context, session_id, Permission.CLASS_MANAGE)
    changes = body.model_dump(exclude_unset=True)
    found = classes.update_session(db, context.tenant.id, session_id, changes)
    return DataResponse(data=_sessions_out(db, context, [found])[0])


@router.post("/class-sessions/{session_id}/cancel", response_model=DataResponse[SessionOut])
def cancel_session(session_id: uuid.UUID, body: CancelSessionIn, context: Manage, db: DbSession):
    _visible(db, context, session_id, Permission.CLASS_MANAGE)
    classes.cancel_sessions(
        db, context.tenant.id, session_id, body.reason, _actor(context), later=body.later
    )
    found = classes.get_session_(db, context.tenant.id, session_id)
    return DataResponse(data=_sessions_out(db, context, [found])[0])


# --- bookings ----------------------------------------------------------------------------


def _roster(
    db: DbSession, context: access.TenantContext, found: ClassSession
) -> DataResponse[RosterOut]:
    tenant = context.tenant
    branch = tenants.get_branch(db, tenant.id, found.branch_id)
    rows = []
    for booking in classes.bookings(db, found):
        member = db.get_one(Member, booking.member_id)
        live = booking.status in (BookingStatus.BOOKED, BookingStatus.WAITLISTED)
        rows.append(
            BookingOut(
                id=booking.id,
                member_id=member.id,
                member_code=member.code,
                full_name=member.full_name,
                phone=member.phone,
                status=booking.status,
                late_cancel=booking.late_cancel,
                promoted=booking.promoted_at is not None,
                problem=classes.refusal(db, tenant, branch, found, member) if live else None,
            )
        )
    session_out = _sessions_out(db, context, [found])[0]
    return DataResponse(data=RosterOut(session=session_out, bookings=rows))


@router.get("/class-sessions/{session_id}", response_model=DataResponse[RosterOut])
def get_roster(session_id: uuid.UUID, context: AnyStaff, db: DbSession):
    found = _visible(db, context, session_id, Permission.CLASS_ATTEND_OWN)
    return _roster(db, context, found)


@router.get(
    "/class-sessions/{session_id}/candidates",
    response_model=DataResponse[list[BookingCandidateOut]],
)
def find_members(
    session_id: uuid.UUID,
    context: Book,
    db: DbSession,
    q: Annotated[str, Query(min_length=2, max_length=100)],
):
    found = _visible(db, context, session_id, Permission.CLASS_BOOK)
    tenant = context.tenant
    branch = tenants.get_branch(db, tenant.id, found.branch_id)
    scope = context.branch_scope(Permission.MEMBER_READ)
    return DataResponse(
        data=[
            BookingCandidateOut(
                member_id=m.id,
                member_code=m.code,
                full_name=m.full_name,
                problem=classes.refusal(db, tenant, branch, found, m),
            )
            for m in attendance.find_members(db, tenant, scope, q)
        ]
    )


@router.post(
    "/class-sessions/{session_id}/bookings",
    status_code=201,
    response_model=DataResponse[RosterOut],
)
def book(session_id: uuid.UUID, body: BookIn, context: Book, db: DbSession):
    _visible(db, context, session_id, Permission.CLASS_BOOK)
    classes.book(db, context.tenant.id, session_id, body.member_id, _actor(context))
    return _roster(db, context, classes.get_session_(db, context.tenant.id, session_id))


def _booking(
    db: DbSession,
    context: access.TenantContext,
    booking_id: uuid.UUID,
    permission: Permission,
) -> tuple[Booking, ClassSession]:
    booking = classes.get_booking(db, context.tenant.id, booking_id)
    return booking, _visible(db, context, booking.session_id, permission)


@router.post("/bookings/{booking_id}/cancel", response_model=DataResponse[RosterOut])
def cancel_booking(booking_id: uuid.UUID, body: CancelBookingIn, context: Book, db: DbSession):
    _, found = _booking(db, context, booking_id, Permission.CLASS_BOOK)
    classes.cancel_booking(db, context.tenant.id, booking_id, _actor(context), body.reason)
    return _roster(db, context, classes.get_session_(db, context.tenant.id, found.id))


@router.post("/bookings/{booking_id}/attendance", response_model=DataResponse[RosterOut])
def mark_attendance(booking_id: uuid.UUID, body: MarkIn, context: AnyStaff, db: DbSession):
    _, found = _booking(db, context, booking_id, Permission.CLASS_ATTEND_OWN)
    classes.mark(
        db,
        context.tenant.id,
        booking_id,
        BookingStatus(body.status),
        _actor(context),
        may_correct_late=context.has(Permission.CLASS_MANAGE, found.branch_id),
    )
    return _roster(db, context, classes.get_session_(db, context.tenant.id, found.id))


@router.get("/members/{member_id}/bookings", response_model=PageResponse[MemberBookingOut])
def member_bookings(
    member_id: uuid.UUID,
    context: Read,
    db: DbSession,
    page: PageNumber = 1,
    page_size: PageSize = 20,
):
    scope = context.branch_scope(Permission.MEMBER_READ)
    member = members.get_member(db, context.tenant.id, member_id, scope)
    if not context.has(Permission.CLASS_READ, member.home_branch_id):
        raise ForbiddenError("You do not have permission to do this.")
    rows, total = classes.member_bookings(db, member, page, page_size)
    names = {t.id: t.name for t in classes.list_types(db, context.tenant.id)}
    branches = {b.id: b.name for b in tenants.list_branches(db, context.tenant.id, None)}
    data = [
        MemberBookingOut(
            id=booking.id,
            session_id=item.id,
            name=names[item.class_type_id],
            branch_name=branches[item.branch_id],
            date=item.date,
            starts=format_time(item.starts_minute),
            status=booking.status,
            late_cancel=booking.late_cancel,
        )
        for booking, item in rows
    ]
    return PageResponse(data=data, meta=PageMeta(page=page, page_size=page_size, total=total))
