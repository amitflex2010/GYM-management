"""Gym profile, branches, hours, holidays, policies, reference data and logo.

Reading needs membership (and, for a branch, access to that branch). A branch the person
cannot see answers 404; one they can see but not change answers 403.
"""

import datetime as dt
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from app.api.deps import DbSession, require_gym_wide, require_in_any_branch
from app.api.v1.config_schemas import (
    BranchOut,
    BranchPolicyIn,
    BranchPolicyOut,
    CreateBranchIn,
    CreateLookupIn,
    DayHoursOut,
    GymPolicyIn,
    GymPolicyOut,
    HolidayIn,
    HolidayOut,
    IntervalOut,
    LookupOut,
    OpenPeriod,
    ProfileIn,
    ProfileOut,
    ScheduleIn,
    ScheduleOut,
    UpdateBranchIn,
    UpdateLookupIn,
    format_time,
)
from app.core.errors import AppError, ForbiddenError, NotFoundError
from app.core.responses import DataResponse
from app.modules.access import service as access
from app.modules.access.permissions import Permission
from app.modules.configuration import service as config
from app.modules.configuration.models import Holiday, LookupCategory, LookupValue
from app.modules.identity.service import log_event
from app.modules.tenants import service as tenants
from app.modules.tenants.models import Branch, BranchStatus

router = APIRouter(prefix="/tenants/{tenant_id}", tags=["configuration"])

Read = Annotated[access.TenantContext, require_in_any_branch(Permission.TENANT_READ)]
ReadBranches = Annotated[access.TenantContext, require_in_any_branch(Permission.BRANCH_READ)]
Configurer = Annotated[access.TenantContext, require_in_any_branch(Permission.BRANCH_CONFIGURE)]
GymConfig = Annotated[access.TenantContext, require_gym_wide(Permission.CONFIG_MANAGE)]
EditTenant = Annotated[access.TenantContext, require_gym_wide(Permission.TENANT_UPDATE)]
ManageBranches = Annotated[access.TenantContext, require_gym_wide(Permission.BRANCH_MANAGE)]


def _changed(context: access.TenantContext, event: str) -> None:
    log_event(event, context.user.id, context.tenant.id)


def _visible_branch(db: DbSession, context: access.TenantContext, branch_id: uuid.UUID) -> Branch:
    if not context.has(Permission.BRANCH_READ, branch_id):
        raise NotFoundError("Branch not found.")
    return tenants.get_branch(db, context.tenant.id, branch_id)


def _configurable_branch(
    db: DbSession, context: access.TenantContext, branch_id: uuid.UUID
) -> Branch:
    branch = _visible_branch(db, context, branch_id)
    if not context.has(Permission.BRANCH_CONFIGURE, branch_id):
        raise ForbiddenError("You cannot change this branch.")
    return branch


def _branch_out(branch: Branch) -> DataResponse[BranchOut]:
    return DataResponse(data=BranchOut.model_validate(branch))


# --- gym profile and logo ----------------------------------------------------------------


@router.get("/profile", response_model=DataResponse[ProfileOut])
def get_profile(context: GymConfig):
    return DataResponse(data=ProfileOut.model_validate(context.tenant))


@router.patch("/profile", response_model=DataResponse[ProfileOut])
def update_profile(body: ProfileIn, context: EditTenant, db: DbSession):
    tenant = tenants.update_tenant(db, context.tenant.id, body.model_dump(exclude_unset=True))
    _changed(context, "gym_profile_updated")
    return DataResponse(data=ProfileOut.model_validate(tenant))


async def _image_body(request: Request) -> bytes:
    """The raw request body, abandoned as soon as it exceeds the limit."""
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > config.LOGO_MAX_BYTES:
            raise AppError("The logo must be at most 512 KB.", code="image_too_large")
    return bytes(data)


@router.put("/logo", status_code=204)
def put_logo(context: EditTenant, data: Annotated[bytes, Depends(_image_body)], db: DbSession):
    config.save_logo(db, context.tenant.id, data)
    _changed(context, "gym_logo_updated")


@router.get("/logo")
def get_logo(context: Read, db: DbSession):
    logo = config.get_logo(db, context.tenant.id)
    return Response(
        logo.data,
        media_type=logo.content_type,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'",
        },
    )


@router.delete("/logo", status_code=204)
def delete_logo(context: EditTenant, db: DbSession):
    config.delete_logo(db, context.tenant.id)
    _changed(context, "gym_logo_removed")


# --- branches ----------------------------------------------------------------------------


@router.get("/branches", response_model=DataResponse[list[BranchOut]])
def list_branches(context: ReadBranches, db: DbSession):
    scope = context.branch_scope(Permission.BRANCH_READ)
    branches = tenants.list_branches(db, context.tenant.id, scope)
    return DataResponse(data=[BranchOut.model_validate(b) for b in branches])


@router.get("/branches/{branch_id}", response_model=DataResponse[BranchOut])
def get_branch(branch_id: uuid.UUID, context: ReadBranches, db: DbSession):
    return _branch_out(_visible_branch(db, context, branch_id))


@router.post("/branches", status_code=201, response_model=DataResponse[BranchOut])
def create_branch(body: CreateBranchIn, context: ManageBranches, db: DbSession):
    branch = tenants.create_branch(db, context.tenant.id, body.model_dump())
    _changed(context, "branch_created")
    return _branch_out(branch)


@router.patch("/branches/{branch_id}", response_model=DataResponse[BranchOut])
def update_branch(branch_id: uuid.UUID, body: UpdateBranchIn, context: Configurer, db: DbSession):
    _configurable_branch(db, context, branch_id)
    changes = body.model_dump(exclude_unset=True)
    branch = tenants.update_branch(db, context.tenant.id, branch_id, changes)
    _changed(context, "branch_updated")
    return _branch_out(branch)


@router.post("/branches/{branch_id}/activate", response_model=DataResponse[BranchOut])
def activate_branch(branch_id: uuid.UUID, context: ManageBranches, db: DbSession):
    changes = {"status": BranchStatus.ACTIVE}
    branch = tenants.update_branch(db, context.tenant.id, branch_id, changes)
    _changed(context, "branch_activated")
    return _branch_out(branch)


@router.post("/branches/{branch_id}/deactivate", response_model=DataResponse[BranchOut])
def deactivate_branch(branch_id: uuid.UUID, context: ManageBranches, db: DbSession):
    changes = {"status": BranchStatus.INACTIVE}
    branch = tenants.update_branch(db, context.tenant.id, branch_id, changes)
    _changed(context, "branch_deactivated")
    return _branch_out(branch)


# --- opening hours -----------------------------------------------------------------------


def _schedule_out(intervals: list[config.Interval], follows_gym: bool) -> DataResponse[ScheduleOut]:
    return DataResponse(
        data=ScheduleOut(
            follows_gym=follows_gym,
            intervals=[
                IntervalOut(
                    weekday=i.weekday,
                    opens=format_time(i.opens_minute),
                    closes=format_time(i.closes_minute),
                )
                for i in intervals
            ],
        )
    )


def _intervals(body: ScheduleIn) -> list[config.Interval]:
    return [config.Interval(i.weekday, i.opens, i.closes) for i in body.intervals]


@router.get("/opening-hours", response_model=DataResponse[ScheduleOut])
def get_gym_hours(context: Read, db: DbSession):
    return _schedule_out(config.get_schedule(db, context.tenant.id, None), False)


@router.put("/opening-hours", response_model=DataResponse[ScheduleOut])
def set_gym_hours(body: ScheduleIn, context: GymConfig, db: DbSession):
    saved = config.replace_schedule(db, context.tenant.id, None, _intervals(body))
    _changed(context, "gym_hours_updated")
    return _schedule_out(saved, False)


@router.get("/branches/{branch_id}/opening-hours", response_model=DataResponse[ScheduleOut])
def get_branch_hours(branch_id: uuid.UUID, context: ReadBranches, db: DbSession):
    branch = _visible_branch(db, context, branch_id)
    scope = branch_id if branch.has_own_hours else None
    return _schedule_out(
        config.get_schedule(db, context.tenant.id, scope), not branch.has_own_hours
    )


@router.put("/branches/{branch_id}/opening-hours", response_model=DataResponse[ScheduleOut])
def set_branch_hours(branch_id: uuid.UUID, body: ScheduleIn, context: Configurer, db: DbSession):
    _configurable_branch(db, context, branch_id)
    saved = config.replace_schedule(db, context.tenant.id, branch_id, _intervals(body))
    _changed(context, "branch_hours_updated")
    return _schedule_out(saved, False)


@router.delete("/branches/{branch_id}/opening-hours", status_code=204)
def reset_branch_hours(branch_id: uuid.UUID, context: Configurer, db: DbSession):
    _configurable_branch(db, context, branch_id)
    config.follow_gym_schedule(db, context.tenant.id, branch_id)
    _changed(context, "branch_hours_reset")


@router.get("/branches/{branch_id}/hours", response_model=DataResponse[DayHoursOut])
def get_day_hours(
    branch_id: uuid.UUID, context: ReadBranches, db: DbSession, date: dt.date | None = None
):
    """What applies on one date (default: today at the branch), holidays included."""
    branch = _visible_branch(db, context, branch_id)
    day = date or config.today_in(context.tenant, branch)
    result = config.hours_on(db, context.tenant, branch, day)
    return DataResponse(
        data=DayHoursOut(
            date=result.date,
            source=result.source,
            holiday_name=result.holiday_name,
            is_closed=not result.intervals,
            intervals=[
                OpenPeriod(opens=format_time(o), closes=format_time(c)) for o, c in result.intervals
            ],
        )
    )


# --- holidays ----------------------------------------------------------------------------


def _holiday_out(h: Holiday) -> HolidayOut:
    return HolidayOut(
        id=h.id,
        date=h.date,
        name=h.name,
        branch_id=h.branch_id,
        opens=None if h.opens_minute is None else format_time(h.opens_minute),
        closes=None if h.closes_minute is None else format_time(h.closes_minute),
    )


@router.get("/holidays", response_model=DataResponse[list[HolidayOut]])
def list_holidays(
    context: Read,
    db: DbSession,
    branch_id: uuid.UUID | None = None,
    start: dt.date | None = None,
    end: dt.date | None = None,
):
    """Gym-wide holidays; with `branch_id`, that branch's too."""
    if branch_id:
        _visible_branch(db, context, branch_id)
    holidays = config.list_holidays(db, context.tenant.id, branch_id, start, end)
    return DataResponse(data=[_holiday_out(h) for h in holidays])


@router.post("/holidays", status_code=201, response_model=DataResponse[HolidayOut])
def add_holiday(body: HolidayIn, context: Configurer, db: DbSession):
    if body.branch_id:
        _configurable_branch(db, context, body.branch_id)
    elif not context.has(Permission.CONFIG_MANAGE):
        raise ForbiddenError("You cannot add gym-wide holidays.")
    holiday = config.add_holiday(
        db,
        Holiday(
            tenant_id=context.tenant.id,
            branch_id=body.branch_id,
            date=body.date,
            name=body.name,
            opens_minute=body.opens,
            closes_minute=body.closes,
        ),
    )
    _changed(context, "holiday_added")
    return DataResponse(data=_holiday_out(holiday))


@router.delete("/holidays/{holiday_id}", status_code=204)
def delete_holiday(holiday_id: uuid.UUID, context: Configurer, db: DbSession):
    holiday = config.get_holiday(db, context.tenant.id, holiday_id)
    if holiday.branch_id:
        _configurable_branch(db, context, holiday.branch_id)
    elif not context.has(Permission.CONFIG_MANAGE):
        raise ForbiddenError("You cannot remove gym-wide holidays.")
    config.delete_holiday(db, holiday)
    _changed(context, "holiday_removed")


# --- operating policies ------------------------------------------------------------------


@router.get("/policies", response_model=DataResponse[GymPolicyOut])
def get_gym_policy(context: Read, db: DbSession):
    return DataResponse(data=GymPolicyOut(**config.effective_policy(db, context.tenant.id)))


@router.put("/policies", response_model=DataResponse[GymPolicyOut])
def set_gym_policy(body: GymPolicyIn, context: GymConfig, db: DbSession):
    config.save_policy(db, context.tenant.id, None, body.model_dump())
    _changed(context, "gym_policy_updated")
    return get_gym_policy(context, db)


def _branch_policy(
    db: DbSession, tenant_id: uuid.UUID, branch_id: uuid.UUID
) -> DataResponse[BranchPolicyOut]:
    return DataResponse(
        data=BranchPolicyOut(
            effective=GymPolicyOut(**config.effective_policy(db, tenant_id, branch_id)),
            overrides=BranchPolicyIn(**config.policy_overrides(db, tenant_id, branch_id)),
        )
    )


@router.get("/branches/{branch_id}/policies", response_model=DataResponse[BranchPolicyOut])
def get_branch_policy(branch_id: uuid.UUID, context: ReadBranches, db: DbSession):
    _visible_branch(db, context, branch_id)
    return _branch_policy(db, context.tenant.id, branch_id)


@router.put("/branches/{branch_id}/policies", response_model=DataResponse[BranchPolicyOut])
def set_branch_policy(
    branch_id: uuid.UUID, body: BranchPolicyIn, context: Configurer, db: DbSession
):
    _configurable_branch(db, context, branch_id)
    config.save_policy(db, context.tenant.id, branch_id, body.model_dump())
    _changed(context, "branch_policy_updated")
    return _branch_policy(db, context.tenant.id, branch_id)


# --- reference data ----------------------------------------------------------------------


@router.get("/lookups", response_model=DataResponse[list[LookupOut]])
def list_lookups(
    context: Read,
    db: DbSession,
    category: LookupCategory | None = None,
    include_inactive: bool = False,
):
    values = config.list_lookups(db, context.tenant.id, category, include_inactive)
    return DataResponse(data=[LookupOut.model_validate(v) for v in values])


@router.post("/lookups/{category}", status_code=201, response_model=DataResponse[LookupOut])
def add_lookup(category: LookupCategory, body: CreateLookupIn, context: GymConfig, db: DbSession):
    value = LookupValue(tenant_id=context.tenant.id, category=category, **body.model_dump())
    config.add_lookup(db, value)
    _changed(context, "lookup_added")
    return DataResponse(data=LookupOut.model_validate(value))


@router.patch("/lookups/{category}/{value_id}", response_model=DataResponse[LookupOut])
def update_lookup(
    category: LookupCategory,
    value_id: uuid.UUID,
    body: UpdateLookupIn,
    context: GymConfig,
    db: DbSession,
):
    value = config.update_lookup(
        db, context.tenant.id, category, value_id, body.model_dump(exclude_unset=True)
    )
    _changed(context, "lookup_updated")
    return DataResponse(data=LookupOut.model_validate(value))
