"""Tenant lifecycle, gym profile and branches."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.modules.tenants.models import Branch, Tenant, TenantStatus

# Deactivation is final: reopening a closed gym is a new, deliberate onboarding.
ALLOWED_TRANSITIONS: dict[TenantStatus, frozenset[TenantStatus]] = {
    TenantStatus.PENDING: frozenset({TenantStatus.ACTIVE, TenantStatus.DEACTIVATED}),
    TenantStatus.ACTIVE: frozenset({TenantStatus.SUSPENDED, TenantStatus.DEACTIVATED}),
    TenantStatus.SUSPENDED: frozenset({TenantStatus.ACTIVE, TenantStatus.DEACTIVATED}),
    TenantStatus.DEACTIVATED: frozenset(),
}


def create_tenant(session: Session, name: str, slug: str) -> Tenant:
    """Does not commit."""
    tenant = Tenant(name=name, slug=slug)
    try:
        with session.begin_nested():
            session.add(tenant)
    except IntegrityError as error:
        if error.orig.diag.constraint_name != "uq_tenants_slug":
            raise
        raise ConflictError("That slug is already in use.", code="slug_taken") from error
    return tenant


def add_first_branch(session: Session, tenant: Tenant) -> Branch:
    """A new gym has one location, named after it, so it can be used straight away.

    Does not commit. More branches can be added, and this one renamed, in the gym's settings.
    """
    branch = Branch(tenant_id=tenant.id, name=tenant.name, code="MAIN")
    session.add(branch)
    return branch


def get_tenant(session: Session, tenant_id: uuid.UUID, *, lock: bool = False) -> Tenant:
    tenant = session.get(Tenant, tenant_id, with_for_update=lock or None)
    if tenant is None:
        raise NotFoundError("Gym not found.")
    return tenant


def list_tenants(session: Session, page: int, page_size: int) -> tuple[list[Tenant], int]:
    total = session.scalar(select(func.count()).select_from(Tenant))
    items = session.scalars(
        select(Tenant)
        .order_by(Tenant.name, Tenant.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return list(items), total


def change_status(session: Session, tenant_id: uuid.UUID, target: TenantStatus) -> Tenant:
    tenant = get_tenant(session, tenant_id, lock=True)
    if target not in ALLOWED_TRANSITIONS[TenantStatus(tenant.status)]:
        raise ConflictError(
            f"A {tenant.status} gym cannot become {target}.", code="invalid_transition"
        )
    tenant.status = target
    session.commit()
    return tenant


def list_branches(
    session: Session, tenant_id: uuid.UUID, only: set[uuid.UUID] | None
) -> list[Branch]:
    query = select(Branch).where(Branch.tenant_id == tenant_id).order_by(Branch.code)
    if only is not None:
        query = query.where(Branch.id.in_(only))
    return list(session.scalars(query))


def get_branch(session: Session, tenant_id: uuid.UUID, branch_id: uuid.UUID) -> Branch:
    branch = session.scalars(
        select(Branch).where(Branch.tenant_id == tenant_id, Branch.id == branch_id)
    ).one_or_none()
    if branch is None:
        raise NotFoundError("Branch not found.")
    return branch


def create_branch(session: Session, tenant_id: uuid.UUID, values: dict) -> Branch:
    branch = Branch(tenant_id=tenant_id, **values)
    try:
        with session.begin_nested():
            session.add(branch)
    except IntegrityError as error:
        if error.orig.diag.constraint_name != "uq_branches_tenant_id_code":
            raise
        raise ConflictError("That branch code is already in use.", code="code_taken") from error
    session.commit()
    return branch


def update_branch(
    session: Session, tenant_id: uuid.UUID, branch_id: uuid.UUID, changes: dict
) -> Branch:
    """Only fields validated by the caller may be passed; the code never changes."""
    branch = get_branch(session, tenant_id, branch_id)
    for name, value in changes.items():
        setattr(branch, name, value)
    session.commit()
    return branch


def update_tenant(session: Session, tenant_id: uuid.UUID, changes: dict) -> Tenant:
    tenant = get_tenant(session, tenant_id, lock=True)
    for name, value in changes.items():
        setattr(tenant, name, value)
    session.commit()
    return tenant
