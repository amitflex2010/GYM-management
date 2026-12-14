"""Staff check-in, visits and the daily attendance view."""

import datetime as dt
import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response
from sqlalchemy import select

from app.api.deps import DbSession, PageNumber, PageSize, require_in_any_branch
from app.api.v1.attendance_schemas import (
    CancelIn,
    CandidateOut,
    CheckInIn,
    CheckInOut,
    SummaryOut,
    VisitOut,
)
from app.core.errors import ForbiddenError, NotFoundError
from app.core.responses import DataResponse, PageMeta, PageResponse
from app.modules.access import service as access
from app.modules.access.permissions import Permission
from app.modules.attendance import service as attendance
from app.modules.attendance.models import Visit
from app.modules.members import service as members
from app.modules.members.models import Member
from app.modules.tenants import service as tenants

router = APIRouter(prefix="/tenants/{tenant_id}", tags=["attendance"])

Read = Annotated[access.TenantContext, require_in_any_branch(Permission.ATTENDANCE_READ)]
Record = Annotated[access.TenantContext, require_in_any_branch(Permission.ATTENDANCE_RECORD)]


def _require_at(context: access.TenantContext, branch_id: uuid.UUID) -> None:
    """404 for a branch the person cannot see; 403 if they see it but may not record there."""
    scope = context.branch_scope(Permission.BRANCH_READ)
    if scope is not None and branch_id not in scope:
        raise NotFoundError("Branch not found.")
    if not context.has(Permission.ATTENDANCE_RECORD, branch_id):
        raise ForbiddenError("You do not have permission to do this.")


def _out(db: DbSession, context: access.TenantContext, visits: list[Visit]) -> list[VisitOut]:
    tenant = context.tenant
    branches = {b.id: b for b in tenants.list_branches(db, tenant.id, None)}
    people = {
        m.id: m
        for m in db.scalars(select(Member).where(Member.id.in_({v.member_id for v in visits})))
    }
    result = []
    for visit in visits:
        branch, member = branches[visit.branch_id], people[visit.member_id]
        clock = attendance.zone(tenant, branch)
        left = visit.checked_out_at
        result.append(
            VisitOut(
                id=visit.id,
                member_id=member.id,
                member_code=member.code,
                full_name=member.full_name,
                branch_id=branch.id,
                branch_name=branch.name,
                visit_date=visit.visit_date,
                checked_in_at=visit.checked_in_at,
                checked_out_at=left,
                in_time=f"{visit.checked_in_at.astimezone(clock):%H:%M}",
                out_time=f"{left.astimezone(clock):%H:%M}" if left else None,
                duration_minutes=int((left - visit.checked_in_at).total_seconds() // 60)
                if left
                else None,
                source=visit.source,
                checked_in_by_name=visit.checked_in_by_name,
                override_reason=visit.override_reason,
                cancel_reason=visit.cancel_reason,
            )
        )
    return result


def _page(db, context, rows, total, page, page_size) -> PageResponse[VisitOut]:
    meta = PageMeta(page=page, page_size=page_size, total=total)
    return PageResponse(data=_out(db, context, rows), meta=meta)


@router.get(
    "/branches/{branch_id}/check-in-candidates", response_model=DataResponse[list[CandidateOut]]
)
def find_members(
    branch_id: uuid.UUID,
    context: Record,
    db: DbSession,
    q: Annotated[str, Query(min_length=2, max_length=100)],
):
    _require_at(context, branch_id)
    tenant = context.tenant
    branch = tenants.get_branch(db, tenant.id, branch_id)
    names = {b.id: b.name for b in tenants.list_branches(db, tenant.id, None)}
    scope = context.branch_scope(Permission.MEMBER_READ)
    result = []
    for member in attendance.find_members(db, tenant, scope, q):
        check = attendance.eligibility(db, tenant, member, branch)
        result.append(
            CandidateOut(
                member_id=member.id,
                member_code=member.code,
                full_name=member.full_name,
                status=member.status,
                home_branch=names[member.home_branch_id],
                allowed=check.allowed,
                reason=check.reason,
                may_override=not check.allowed
                and check.may_override
                and context.has(Permission.ATTENDANCE_OVERRIDE, branch_id),
            )
        )
    return DataResponse(data=result)


@router.post(
    "/branches/{branch_id}/check-ins", status_code=201, response_model=DataResponse[CheckInOut]
)
def check_in(
    branch_id: uuid.UUID, body: CheckInIn, context: Record, db: DbSession, response: Response
):
    _require_at(context, branch_id)
    visit, duplicate = attendance.check_in(
        db,
        context.tenant.id,
        branch_id,
        body.member_id,
        members.Actor(context.user.id, context.membership.full_name),
        override_reason=body.override_reason or None,
        may_override=context.has(Permission.ATTENDANCE_OVERRIDE, branch_id),
    )
    if duplicate:
        response.status_code = 200
    return DataResponse(data=CheckInOut(visit=_out(db, context, [visit])[0], duplicate=duplicate))


def _visit(db: DbSession, context: access.TenantContext, visit_id: uuid.UUID) -> Visit:
    scope = context.branch_scope(Permission.ATTENDANCE_RECORD)
    return attendance.get_visit(db, context.tenant.id, visit_id, scope)


@router.post("/visits/{visit_id}/check-out", response_model=DataResponse[VisitOut])
def check_out(visit_id: uuid.UUID, context: Record, db: DbSession):
    visit = attendance.check_out(db, _visit(db, context, visit_id))
    return DataResponse(data=_out(db, context, [visit])[0])


@router.post("/visits/{visit_id}/cancel", response_model=DataResponse[VisitOut])
def cancel(visit_id: uuid.UUID, body: CancelIn, context: Record, db: DbSession):
    visit = _visit(db, context, visit_id)
    visit = attendance.cancel(
        db,
        visit,
        body.reason,
        may_cancel_old=context.has(Permission.ATTENDANCE_OVERRIDE, visit.branch_id),
    )
    return DataResponse(data=_out(db, context, [visit])[0])


@router.get("/visits", response_model=PageResponse[VisitOut])
def list_visits(
    context: Read,
    db: DbSession,
    branch_id: uuid.UUID | None = None,
    first: dt.date | None = None,
    last: dt.date | None = None,
    page: PageNumber = 1,
    page_size: PageSize = 20,
):
    rows, total = attendance.history(
        db,
        context.tenant.id,
        context.branch_scope(Permission.ATTENDANCE_READ),
        branch_id=branch_id,
        first=first,
        last=last,
        page=page,
        page_size=page_size,
    )
    return _page(db, context, rows, total, page, page_size)


@router.get("/members/{member_id}/visits", response_model=PageResponse[VisitOut])
def member_visits(
    member_id: uuid.UUID,
    context: Read,
    db: DbSession,
    page: PageNumber = 1,
    page_size: PageSize = 20,
):
    """Someone who may see the member sees their visits to every branch."""
    scope = context.branch_scope(Permission.MEMBER_READ)
    member = members.get_member(db, context.tenant.id, member_id, scope)
    if not context.has(Permission.ATTENDANCE_READ, member.home_branch_id):
        raise ForbiddenError("You do not have permission to do this.")
    rows, total = attendance.history(
        db, context.tenant.id, None, member_id=member.id, page=page, page_size=page_size
    )
    return _page(db, context, rows, total, page, page_size)


@router.get("/attendance/summary", response_model=DataResponse[SummaryOut])
def summary(
    context: Read,
    db: DbSession,
    date: dt.date | None = None,
    branch_id: uuid.UUID | None = None,
):
    tenant = context.tenant
    if date is None:
        date = (
            attendance.now()
            .astimezone(attendance.zone(tenant, tenants.get_branch(db, tenant.id, branch_id)))
            .date()
            if branch_id
            else members.today(tenant)
        )
    scope = context.branch_scope(Permission.ATTENDANCE_READ)
    return DataResponse(data=SummaryOut(**attendance.summary(db, tenant, scope, date, branch_id)))
