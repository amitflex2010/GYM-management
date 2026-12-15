"""Membership plans, a member's subscriptions, and renewal lists."""

import datetime as dt
import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Query

from app.api.deps import (
    DbSession,
    PageNumber,
    PageSize,
    require_gym_wide,
    require_in_any_branch,
)
from app.api.v1.plan_schemas import (
    ChangePlanIn,
    ExtendIn,
    FreezeIn,
    FreezeOut,
    MembershipViewOut,
    PlanIn,
    PlanOut,
    PlanPatchIn,
    ReasonIn,
    RenewalOut,
    SubscribeIn,
    SubscriptionOut,
)
from app.core.errors import ForbiddenError
from app.core.responses import DataResponse, PageMeta, PageResponse
from app.modules.access import service as access
from app.modules.access.permissions import Permission
from app.modules.configuration import service as configuration
from app.modules.members import service as members
from app.modules.members.models import Member
from app.modules.memberships import rules
from app.modules.memberships import service as memberships
from app.modules.memberships.models import Subscription

router = APIRouter(prefix="/tenants/{tenant_id}", tags=["memberships"])

Read = Annotated[access.TenantContext, require_in_any_branch(Permission.MEMBER_READ)]
Sell = Annotated[access.TenantContext, require_in_any_branch(Permission.SUBSCRIPTION_MANAGE)]
Senior = Annotated[access.TenantContext, require_in_any_branch(Permission.SUBSCRIPTION_ADMIN)]
ManagePlans = Annotated[access.TenantContext, require_gym_wide(Permission.PLAN_MANAGE)]


# --- plans -------------------------------------------------------------------------------


@router.get("/membership-plans", response_model=DataResponse[list[PlanOut]])
def list_plans(context: Read, db: DbSession, include_inactive: bool = False):
    plans = memberships.list_plans(db, context.tenant.id, include_inactive)
    return DataResponse(data=[PlanOut.model_validate(p) for p in plans])


@router.post("/membership-plans", status_code=201, response_model=DataResponse[PlanOut])
def create_plan(body: PlanIn, context: ManagePlans, db: DbSession):
    plan = memberships.save_plan(db, context.tenant.id, None, body.model_dump())
    return DataResponse(data=PlanOut.model_validate(plan))


@router.patch("/membership-plans/{plan_id}", response_model=DataResponse[PlanOut])
def update_plan(plan_id: uuid.UUID, body: PlanPatchIn, context: ManagePlans, db: DbSession):
    changes = body.model_dump(exclude_unset=True)
    plan = memberships.save_plan(db, context.tenant.id, plan_id, changes)
    return DataResponse(data=PlanOut.model_validate(plan))


# --- a member's subscriptions ------------------------------------------------------------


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


def _out(subscription: Subscription, today: dt.date) -> SubscriptionOut:
    values = {
        name: getattr(subscription, name)
        for name in SubscriptionOut.model_fields
        if name not in ("status", "days_remaining", "freezes")
    }
    return SubscriptionOut(
        **values,
        status=rules.status_on(subscription, today),
        days_remaining=rules.days_remaining(subscription, today),
        freezes=[FreezeOut.model_validate(f) for f in subscription.freezes],
    )


def _one(context, subscription: Subscription) -> DataResponse[SubscriptionOut]:
    return DataResponse(data=_out(subscription, members.today(context.tenant)))


BASE = "/members/{member_id}/subscriptions"
ONE = BASE + "/{subscription_id}"


def membership_view(
    db: DbSession, context: access.TenantContext, member: Member
) -> MembershipViewOut:
    subscriptions = memberships.list_subscriptions(db, member)
    today = members.today(context.tenant)
    policy = configuration.effective_policy(db, context.tenant.id, member.home_branch_id)
    entitled, reason, current = rules.entitlement(
        member.status, subscriptions, today, policy["membership_grace_days"]
    )
    return MembershipViewOut(
        entitled=entitled,
        reason=reason,
        current_id=current.id if current else None,
        subscriptions=[_out(s, today) for s in subscriptions],
    )


@router.get(BASE, response_model=DataResponse[MembershipViewOut])
def view_subscriptions(member_id: uuid.UUID, context: Read, db: DbSession):
    member = _member(db, context, member_id, Permission.MEMBER_READ)
    return DataResponse(data=membership_view(db, context, member))


@router.post(BASE, status_code=201, response_model=DataResponse[SubscriptionOut])
def subscribe(member_id: uuid.UUID, body: SubscribeIn, context: Sell, db: DbSession):
    member = _member(db, context, member_id, Permission.SUBSCRIPTION_MANAGE)
    subscription = memberships.subscribe(
        db,
        member,
        _actor(context),
        body.plan_id,
        start_date=body.start_date,
        price=body.price,
        is_senior=context.has(Permission.SUBSCRIPTION_ADMIN, member.home_branch_id),
    )
    return _one(context, subscription)


@router.post(ONE + "/change", status_code=201, response_model=DataResponse[SubscriptionOut])
def change_plan(
    member_id: uuid.UUID,
    subscription_id: uuid.UUID,
    body: ChangePlanIn,
    context: Sell,
    db: DbSession,
):
    member = _member(db, context, member_id, Permission.SUBSCRIPTION_MANAGE)
    subscription = memberships.change_plan(
        db,
        member,
        _actor(context),
        subscription_id,
        body.plan_id,
        price=body.price,
        is_senior=context.has(Permission.SUBSCRIPTION_ADMIN, member.home_branch_id),
    )
    return _one(context, subscription)


@router.post(ONE + "/freeze", response_model=DataResponse[SubscriptionOut])
def freeze(
    member_id: uuid.UUID,
    subscription_id: uuid.UUID,
    body: FreezeIn,
    context: Sell,
    db: DbSession,
):
    member = _member(db, context, member_id, Permission.SUBSCRIPTION_MANAGE)
    subscription = memberships.freeze(
        db,
        member,
        _actor(context),
        subscription_id,
        body.start_date,
        body.end_date,
        body.reason or None,
    )
    return _one(context, subscription)


@router.post(ONE + "/unfreeze", response_model=DataResponse[SubscriptionOut])
def unfreeze(member_id: uuid.UUID, subscription_id: uuid.UUID, context: Sell, db: DbSession):
    member = _member(db, context, member_id, Permission.SUBSCRIPTION_MANAGE)
    return _one(context, memberships.unfreeze(db, member, _actor(context), subscription_id))


@router.post(ONE + "/extend", response_model=DataResponse[SubscriptionOut])
def extend(
    member_id: uuid.UUID,
    subscription_id: uuid.UUID,
    body: ExtendIn,
    context: Senior,
    db: DbSession,
):
    member = _member(db, context, member_id, Permission.SUBSCRIPTION_ADMIN)
    subscription = memberships.extend(
        db, member, _actor(context), subscription_id, body.days, body.reason
    )
    return _one(context, subscription)


@router.post(ONE + "/cancel", response_model=DataResponse[SubscriptionOut])
def cancel(
    member_id: uuid.UUID,
    subscription_id: uuid.UUID,
    body: ReasonIn,
    context: Senior,
    db: DbSession,
):
    member = _member(db, context, member_id, Permission.SUBSCRIPTION_ADMIN)
    subscription = memberships.cancel(db, member, _actor(context), subscription_id, body.reason)
    return _one(context, subscription)


@router.post(ONE + "/suspend", response_model=DataResponse[SubscriptionOut])
def suspend(
    member_id: uuid.UUID,
    subscription_id: uuid.UUID,
    body: ReasonIn,
    context: Senior,
    db: DbSession,
):
    member = _member(db, context, member_id, Permission.SUBSCRIPTION_ADMIN)
    subscription = memberships.suspend(db, member, _actor(context), subscription_id, body.reason)
    return _one(context, subscription)


@router.post(ONE + "/resume", response_model=DataResponse[SubscriptionOut])
def resume(member_id: uuid.UUID, subscription_id: uuid.UUID, context: Senior, db: DbSession):
    member = _member(db, context, member_id, Permission.SUBSCRIPTION_ADMIN)
    return _one(context, memberships.resume(db, member, _actor(context), subscription_id))


# --- renewals and expiry -----------------------------------------------------------------


@router.get("/renewals", response_model=PageResponse[RenewalOut])
def list_renewals(
    context: Read,
    db: DbSession,
    view: Literal["upcoming", "overdue"] = "upcoming",
    days: Annotated[int | None, Query(ge=0, le=366)] = None,
    branch_id: uuid.UUID | None = None,
    page: PageNumber = 1,
    page_size: PageSize = 20,
):
    overdue = view == "overdue"
    if days is None:
        policy = configuration.effective_policy(db, context.tenant.id)
        days = 30 if overdue else policy["expiry_reminder_days"]
    rows, total = memberships.renewals(
        db,
        context.tenant,
        context.branch_scope(Permission.MEMBER_READ),
        overdue=overdue,
        days=days,
        branch_id=branch_id,
        page=page,
        page_size=page_size,
    )
    today = members.today(context.tenant)
    data = [
        RenewalOut(
            member_id=member.id,
            member_code=member.code,
            full_name=member.full_name,
            phone=member.phone,
            plan_name=subscription.plan_name,
            end_date=subscription.end_date,
            status=rules.status_on(subscription, today),
        )
        for subscription, member in rows
    ]
    return PageResponse(data=data, meta=PageMeta(page=page, page_size=page_size, total=total))
