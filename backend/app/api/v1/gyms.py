"""Endpoints inside one gym. The tenant id in the path is verified against membership."""

import uuid
from typing import Annotated

from fastapi import APIRouter

from app.api.deps import (
    DbSession,
    NotifierDep,
    PageNumber,
    PageSize,
    require_gym_wide,
    require_in_any_branch,
)
from app.api.v1.schemas import (
    GymUserOut,
    InviteUserIn,
    RoleIn,
    SetRolesIn,
    TenantOut,
)
from app.core.responses import DataResponse, PageMeta, PageResponse
from app.modules.access import service as access
from app.modules.access.permissions import Permission

router = APIRouter(prefix="/tenants/{tenant_id}", tags=["gym"])

ReadTenant = Annotated[access.TenantContext, require_in_any_branch(Permission.TENANT_READ)]
ReadUsers = Annotated[access.TenantContext, require_gym_wide(Permission.USER_READ)]
ManageUsers = Annotated[access.TenantContext, require_gym_wide(Permission.USER_MANAGE)]


def _grants(roles: list[RoleIn]) -> list[access.Grant]:
    return [access.Grant(r.role, r.branch_id) for r in roles]


def _user(membership) -> DataResponse[GymUserOut]:
    return DataResponse(data=GymUserOut.of(membership))


@router.get("", response_model=DataResponse[TenantOut])
def get_gym(context: ReadTenant):
    return DataResponse(data=TenantOut.model_validate(context.tenant))


@router.get("/users", response_model=PageResponse[GymUserOut])
def list_users(context: ReadUsers, db: DbSession, page: PageNumber = 1, page_size: PageSize = 20):
    items, total = access.list_users(db, context.tenant.id, page, page_size)
    return PageResponse(
        data=[GymUserOut.of(m) for m in items],
        meta=PageMeta(page=page, page_size=page_size, total=total),
    )


@router.get("/users/{user_id}", response_model=DataResponse[GymUserOut])
def get_user(user_id: uuid.UUID, context: ReadUsers, db: DbSession):
    return _user(access.get_user(db, context.tenant.id, user_id))


@router.post("/users", status_code=201, response_model=DataResponse[GymUserOut])
def invite_user(body: InviteUserIn, context: ManageUsers, db: DbSession, notifier: NotifierDep):
    membership = access.invite_user(
        db, notifier, context, body.email, body.full_name, _grants(body.roles)
    )
    return _user(membership)


@router.put("/users/{user_id}/roles", response_model=DataResponse[GymUserOut])
def set_roles(user_id: uuid.UUID, body: SetRolesIn, context: ManageUsers, db: DbSession):
    return _user(access.set_roles(db, context, user_id, _grants(body.roles)))


@router.post("/users/{user_id}/activate", response_model=DataResponse[GymUserOut])
def activate_user(user_id: uuid.UUID, context: ManageUsers, db: DbSession):
    return _user(access.set_user_active(db, context, user_id, True))


@router.post("/users/{user_id}/deactivate", response_model=DataResponse[GymUserOut])
def deactivate_user(user_id: uuid.UUID, context: ManageUsers, db: DbSession):
    return _user(access.set_user_active(db, context, user_id, False))


@router.post("/users/{user_id}/resend-invitation", status_code=202)
def resend_invitation(
    user_id: uuid.UUID, context: ManageUsers, db: DbSession, notifier: NotifierDep
):
    access.resend_invitation(db, notifier, context, user_id)
