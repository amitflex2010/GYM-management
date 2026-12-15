"""Platform administration. Deliberately gives no access to any gym's business data."""

import uuid

from fastapi import APIRouter, Depends

from app.api.deps import DbSession, NotifierDep, PageNumber, PageSize, require_platform_admin
from app.api.v1.schemas import AccountIn, CreateTenantIn, OwnerIn, TenantOut
from app.core.errors import ConflictError, NotFoundError
from app.core.responses import DataResponse, PageMeta, PageResponse
from app.modules.access import service as access
from app.modules.configuration import service as configuration
from app.modules.identity import service as identity
from app.modules.identity.models import UserStatus
from app.modules.tenants import service as tenants
from app.modules.tenants.models import Tenant, TenantStatus

router = APIRouter(
    prefix="/platform", tags=["platform"], dependencies=[Depends(require_platform_admin)]
)


def _tenant(tenant: Tenant) -> DataResponse[TenantOut]:
    return DataResponse(data=TenantOut.model_validate(tenant))


@router.post("/tenants", status_code=201, response_model=DataResponse[TenantOut])
def create_tenant(body: CreateTenantIn, db: DbSession, notifier: NotifierDep):
    """Creates a pending gym with its first branch and invites its first owner."""
    tenant = tenants.create_tenant(db, body.name, body.slug)
    tenants.add_first_branch(db, tenant)
    configuration.seed_lookups(db, tenant.id)
    # invite_owner commits, so gym, branch and owner are created together or not at all.
    access.invite_owner(db, notifier, tenant.id, body.owner.email, body.owner.full_name)
    return _tenant(tenant)


@router.get("/tenants", response_model=PageResponse[TenantOut])
def list_tenants(db: DbSession, page: PageNumber = 1, page_size: PageSize = 20):
    items, total = tenants.list_tenants(db, page, page_size)
    return PageResponse(
        data=[TenantOut.model_validate(t) for t in items],
        meta=PageMeta(page=page, page_size=page_size, total=total),
    )


@router.get("/tenants/{tenant_id}", response_model=DataResponse[TenantOut])
def get_tenant(tenant_id: uuid.UUID, db: DbSession):
    return _tenant(tenants.get_tenant(db, tenant_id))


@router.post("/tenants/{tenant_id}/activate", response_model=DataResponse[TenantOut])
def activate_tenant(tenant_id: uuid.UUID, db: DbSession):
    return _tenant(tenants.change_status(db, tenant_id, TenantStatus.ACTIVE))


@router.post("/tenants/{tenant_id}/suspend", response_model=DataResponse[TenantOut])
def suspend_tenant(tenant_id: uuid.UUID, db: DbSession):
    return _tenant(tenants.change_status(db, tenant_id, TenantStatus.SUSPENDED))


@router.post("/tenants/{tenant_id}/deactivate", response_model=DataResponse[TenantOut])
def deactivate_tenant(tenant_id: uuid.UUID, db: DbSession):
    return _tenant(tenants.change_status(db, tenant_id, TenantStatus.DEACTIVATED))


@router.post("/tenants/{tenant_id}/owner-invitations", status_code=202)
def invite_owner(tenant_id: uuid.UUID, body: OwnerIn, db: DbSession, notifier: NotifierDep):
    """Sends a pending owner a fresh link, or invites another owner."""
    access.invite_owner(db, notifier, tenant_id, body.email, body.full_name)


def _set_account_status(db: DbSession, email: str, status: UserStatus) -> None:
    user = identity.find_user_by_email(db, email)
    if user is None:
        raise NotFoundError("Account not found.")
    if user.is_platform_admin and status == UserStatus.INACTIVE:
        raise ConflictError("Platform administrators cannot be deactivated here.")
    identity.set_account_status(db, user, status)


# The address travels in the body because URL paths are logged.
@router.post("/accounts/deactivate", status_code=204)
def deactivate_account(body: AccountIn, db: DbSession):
    _set_account_status(db, body.email, UserStatus.INACTIVE)


@router.post("/accounts/activate", status_code=204)
def activate_account(body: AccountIn, db: DbSession):
    _set_account_status(db, body.email, UserStatus.ACTIVE)
