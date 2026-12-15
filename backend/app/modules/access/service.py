"""Gym user administration and resolution of what a signed-in person may do in a gym.

Every change to memberships locks the tenant row first. That serialises them per gym, so
rules such as "at least one active owner" cannot be broken by two requests at once.
"""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.errors import ConflictError, ForbiddenError, NotFoundError
from app.modules.access.models import MembershipStatus, RoleAssignment, TenantMembership
from app.modules.access.permissions import (
    OWNER_MANAGED_ROLES,
    ROLE_PERMISSIONS,
    Permission,
    Role,
)
from app.modules.identity import service as identity
from app.modules.identity.models import TokenPurpose, User, UserStatus
from app.modules.identity.notifications import Notifier
from app.modules.identity.security import hash_password
from app.modules.tenants.models import Branch, BranchStatus, Tenant, TenantStatus


@dataclass(frozen=True)
class Grant:
    role: Role
    branch_id: uuid.UUID | None


@dataclass(frozen=True)
class TenantContext:
    """A verified, active person in an active gym. Built on the server for every request."""

    user: User
    tenant: Tenant
    membership: TenantMembership
    grants: tuple[Grant, ...]

    def has(self, permission: Permission, branch_id: uuid.UUID | None = None) -> bool:
        """Without a branch, only gym-wide roles count."""
        return any(
            permission in ROLE_PERMISSIONS[grant.role]
            and (grant.branch_id is None or grant.branch_id == branch_id)
            for grant in self.grants
        )

    def has_anywhere(self, permission: Permission) -> bool:
        return any(permission in ROLE_PERMISSIONS[grant.role] for grant in self.grants)

    def branch_scope(self, permission: Permission) -> set[uuid.UUID] | None:
        """Branches where the permission applies; None means every branch."""
        if self.has(permission):
            return None
        return {
            g.branch_id
            for g in self.grants
            if g.branch_id and permission in ROLE_PERMISSIONS[g.role]
        }

    @property
    def is_owner(self) -> bool:
        return any(grant.role == Role.GYM_OWNER for grant in self.grants)


def resolve_context(session: Session, user: User, tenant_id: uuid.UUID) -> TenantContext:
    """The tenant id from the URL is only a request; membership is what grants access."""
    row = session.execute(
        select(Tenant, TenantMembership)
        .join(TenantMembership, TenantMembership.tenant_id == Tenant.id)
        .where(Tenant.id == tenant_id, TenantMembership.user_id == user.id)
        .options(selectinload(TenantMembership.assignments))
        .execution_options(populate_existing=True)
    ).one_or_none()
    # Same answer for "no such gym" and "not yours", so gyms cannot be probed.
    if row is None or row[1].status != MembershipStatus.ACTIVE:
        raise NotFoundError("Gym not found.")
    tenant, membership = row
    if tenant.status != TenantStatus.ACTIVE:
        raise ForbiddenError("This gym is not currently active.", code="tenant_unavailable")
    grants = tuple(Grant(Role(a.role), a.branch_id) for a in membership.assignments)
    return TenantContext(user, tenant, membership, grants)


def list_memberships(session: Session, user_id: uuid.UUID) -> list[tuple[Tenant, TenantMembership]]:
    rows = session.execute(
        select(Tenant, TenantMembership)
        .join(TenantMembership, TenantMembership.tenant_id == Tenant.id)
        .where(
            TenantMembership.user_id == user_id,
            TenantMembership.status == MembershipStatus.ACTIVE,
        )
        .options(selectinload(TenantMembership.assignments))
        .order_by(Tenant.name)
    )
    return [(tenant, membership) for tenant, membership in rows]


# --- user administration -----------------------------------------------------------------


def lock_tenant(session: Session, tenant_id: uuid.UUID) -> Tenant:
    tenant = session.scalars(
        select(Tenant)
        .where(Tenant.id == tenant_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one_or_none()
    if tenant is None:
        raise NotFoundError("Gym not found.")
    return tenant


def _lock_and_recheck(session: Session, context: TenantContext) -> TenantContext:
    """Re-reads the actor's rights after locking; they may have just been changed."""
    lock_tenant(session, context.tenant.id)
    fresh = resolve_context(session, context.user, context.tenant.id)
    if not fresh.has(Permission.USER_MANAGE):
        raise ForbiddenError("You do not have permission to manage users.")
    return fresh


def list_users(
    session: Session, tenant_id: uuid.UUID, page: int, page_size: int
) -> tuple[list[TenantMembership], int]:
    where = TenantMembership.tenant_id == tenant_id
    total = session.scalar(select(func.count()).select_from(TenantMembership).where(where))
    items = session.scalars(
        select(TenantMembership)
        .where(where)
        .options(selectinload(TenantMembership.assignments), selectinload(TenantMembership.user))
        .order_by(TenantMembership.full_name, TenantMembership.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return list(items), total


def get_user(session: Session, tenant_id: uuid.UUID, membership_id: uuid.UUID) -> TenantMembership:
    membership = session.scalars(
        select(TenantMembership)
        .where(TenantMembership.tenant_id == tenant_id, TenantMembership.id == membership_id)
        .options(selectinload(TenantMembership.assignments))
        .execution_options(populate_existing=True)
    ).one_or_none()
    if membership is None:
        raise NotFoundError("User not found.")
    return membership


def _require_may_manage(context: TenantContext, roles: Iterable[str]) -> None:
    if not context.is_owner and OWNER_MANAGED_ROLES.intersection(roles):
        raise ForbiddenError("Only a gym owner can manage owners and admins.")


def _require_tenant_branches(
    session: Session,
    tenant_id: uuid.UUID,
    grants: Iterable[Grant],
    held: Iterable[uuid.UUID | None] = (),
) -> None:
    """Branches must belong to the gym; new roles cannot be given in an inactive one."""
    wanted = {g.branch_id for g in grants if g.branch_id}
    if not wanted:
        return
    found = dict(
        session.execute(
            select(Branch.id, Branch.status).where(
                Branch.tenant_id == tenant_id, Branch.id.in_(wanted)
            )
        ).all()
    )
    if wanted - set(found):
        raise NotFoundError("Branch not found.")
    if any(found[b] != BranchStatus.ACTIVE for b in wanted - set(held)):
        raise ConflictError("That branch is inactive.", code="branch_inactive")


def _is_active_owner(membership: TenantMembership) -> bool:
    return membership.status == MembershipStatus.ACTIVE and any(
        a.role == Role.GYM_OWNER for a in membership.assignments
    )


def _require_another_owner(session: Session, membership: TenantMembership) -> None:
    others = session.scalar(
        select(func.count())
        .select_from(TenantMembership)
        .join(RoleAssignment, RoleAssignment.membership_id == TenantMembership.id)
        .join(User, User.id == TenantMembership.user_id)
        .where(
            TenantMembership.tenant_id == membership.tenant_id,
            TenantMembership.id != membership.id,
            TenantMembership.status == MembershipStatus.ACTIVE,
            RoleAssignment.role == Role.GYM_OWNER,
            User.status == UserStatus.ACTIVE,
        )
    )
    if not others:
        raise ConflictError("A gym must keep at least one active owner.", code="last_owner")


def _replace_assignments(
    session: Session, membership: TenantMembership, grants: Iterable[Grant]
) -> None:
    membership.assignments.clear()
    session.flush()  # delete before insert, or unchanged roles collide with the unique constraint
    membership.assignments.extend(
        RoleAssignment(tenant_id=membership.tenant_id, role=g.role, branch_id=g.branch_id)
        for g in sorted(set(grants), key=lambda g: (g.role, str(g.branch_id)))
    )
    session.flush()


def _issue_invitation(session: Session, membership: TenantMembership) -> tuple[str, str]:
    """Returns (email, token) to send once the transaction is committed."""
    identity.revoke_tokens(session, TokenPurpose.INVITATION, membership_id=membership.id)
    ttl = timedelta(hours=get_settings().invitation_ttl_hours)
    token = identity.issue_token(
        session, membership.user_id, TokenPurpose.INVITATION, ttl, membership.id
    )
    return membership.user.email, token


def _send_invitation(notifier: Notifier, tenant_name: str, delivery: tuple[str, str]) -> None:
    email, token = delivery
    notifier.send_link(email, f"Invitation to {tenant_name}", "accept-invite", token)


def _add_membership(
    session: Session, tenant_id: uuid.UUID, email: str, full_name: str, grants: Iterable[Grant]
) -> tuple[TenantMembership, tuple[str, str]]:
    """Creates the account if needed and an invited membership. Does not commit.

    An existing account is reused, and the outcome looks identical to the caller.
    """
    user = identity.find_user_by_email(session, email)
    if user is None:
        user = User(email=identity.normalize_email(email), full_name=full_name)
        try:
            with session.begin_nested():
                session.add(user)
        except IntegrityError as error:
            # Another gym created the same new account at this moment.
            raise ConflictError("Please try the invitation again.") from error
    exists = session.scalar(
        select(TenantMembership.id).where(
            TenantMembership.tenant_id == tenant_id, TenantMembership.user_id == user.id
        )
    )
    if exists:
        raise ConflictError("This person is already a user of the gym.", code="user_exists")
    membership = TenantMembership(
        tenant_id=tenant_id, user=user, full_name=full_name, status=MembershipStatus.INVITED
    )
    session.add(membership)
    session.flush()
    _replace_assignments(session, membership, grants)
    return membership, _issue_invitation(session, membership)


def invite_user(
    session: Session,
    notifier: Notifier,
    context: TenantContext,
    email: str,
    full_name: str,
    grants: list[Grant],
) -> TenantMembership:
    context = _lock_and_recheck(session, context)
    _require_may_manage(context, [g.role for g in grants])
    tenant_id, tenant_name = context.tenant.id, context.tenant.name
    _require_tenant_branches(session, tenant_id, grants)
    membership, delivery = _add_membership(session, tenant_id, email, full_name, grants)
    session.commit()
    identity.log_event("user_invited", membership.user_id, tenant_id)
    _send_invitation(notifier, tenant_name, delivery)
    return membership


def invite_owner(
    session: Session, notifier: Notifier, tenant_id: uuid.UUID, email: str, full_name: str
) -> None:
    """Platform administrators only: the first owner, or a fresh link for a pending one."""
    tenant = lock_tenant(session, tenant_id)
    if tenant.status == TenantStatus.DEACTIVATED:
        raise ConflictError("The gym is deactivated.", code="invalid_state")
    user = identity.find_user_by_email(session, email)
    existing = None
    if user:
        existing = session.scalars(
            select(TenantMembership)
            .where(TenantMembership.tenant_id == tenant_id, TenantMembership.user_id == user.id)
            .options(selectinload(TenantMembership.assignments))
        ).one_or_none()
    if existing:
        pending_owner = existing.status == MembershipStatus.INVITED and any(
            a.role == Role.GYM_OWNER for a in existing.assignments
        )
        if not pending_owner:
            raise ConflictError("This person is already a user of the gym.", code="user_exists")
        delivery = _issue_invitation(session, existing)
    else:
        _, delivery = _add_membership(
            session, tenant_id, email, full_name, [Grant(Role.GYM_OWNER, None)]
        )
    name = tenant.name
    session.commit()
    identity.log_event("owner_invited", tenant_id=tenant_id)
    _send_invitation(notifier, name, delivery)


def _lock_and_recheck_member(session: Session, context: TenantContext, member) -> TenantContext:
    """For staff who manage members, who need not manage users."""
    lock_tenant(session, context.tenant.id)
    fresh = resolve_context(session, context.user, context.tenant.id)
    if not fresh.has(Permission.MEMBER_MANAGE, member.home_branch_id):
        raise ForbiddenError("You do not have permission to do this.")
    return fresh


def portal_status(session: Session, membership_id: uuid.UUID | None) -> str:
    """none, invited, active or inactive."""
    if membership_id is None:
        return "none"
    return session.get_one(TenantMembership, membership_id).status


def invite_to_portal(
    session: Session, notifier: Notifier, context: TenantContext, member
) -> TenantMembership:
    """Gives a member a sign-in for the member portal, or sends the invitation again.

    `member` is a members.models.Member; it is not imported here, as that module uses this one.
    """
    context = _lock_and_recheck_member(session, context, member)
    if not member.email:
        raise ConflictError("Add the member's email address first.", code="email_required")
    tenant_id, tenant_name = context.tenant.id, context.tenant.name
    if member.membership_id is None:
        grants = [Grant(Role.MEMBER, member.home_branch_id)]
        _require_tenant_branches(session, tenant_id, grants)
        membership, delivery = _add_membership(
            session, tenant_id, member.email, member.full_name, grants
        )
        member.membership_id = membership.id
    else:
        membership = session.get_one(TenantMembership, member.membership_id)
        if membership.status == MembershipStatus.ACTIVE:
            raise ConflictError("This member already has a sign-in.", code="already_active")
        # Someone whose access was removed has to accept again.
        membership.status = MembershipStatus.INVITED
        delivery = _issue_invitation(session, membership)
    session.commit()
    identity.log_event("member_invited", membership.user_id, tenant_id)
    _send_invitation(notifier, tenant_name, delivery)
    return membership


def revoke_portal(session: Session, context: TenantContext, member) -> None:
    """Ends the member's sign-in to this gym. Their account and other gyms are untouched."""
    context = _lock_and_recheck_member(session, context, member)
    if member.membership_id is None:
        raise ConflictError("This member has no sign-in.", code="not_invited")
    membership = session.get_one(TenantMembership, member.membership_id)
    membership.status = MembershipStatus.INACTIVE
    identity.revoke_tokens(session, TokenPurpose.INVITATION, membership_id=membership.id)
    session.commit()
    identity.log_event("member_portal_revoked", membership.user_id, context.tenant.id)


def resend_invitation(
    session: Session, notifier: Notifier, context: TenantContext, membership_id: uuid.UUID
) -> None:
    context = _lock_and_recheck(session, context)
    membership = get_user(session, context.tenant.id, membership_id)
    _require_may_manage(context, [a.role for a in membership.assignments])
    if membership.status != MembershipStatus.INVITED:
        raise ConflictError("This user has no pending invitation.", code="invalid_state")
    tenant_name = context.tenant.name
    delivery = _issue_invitation(session, membership)
    session.commit()
    _send_invitation(notifier, tenant_name, delivery)


def set_roles(
    session: Session, context: TenantContext, membership_id: uuid.UUID, grants: list[Grant]
) -> TenantMembership:
    context = _lock_and_recheck(session, context)
    tenant_id = context.tenant.id
    membership = get_user(session, tenant_id, membership_id)
    _require_may_manage(context, [a.role for a in membership.assignments])
    _require_may_manage(context, [g.role for g in grants])
    held = [a.branch_id for a in membership.assignments]
    _require_tenant_branches(session, tenant_id, grants, held)
    if _is_active_owner(membership) and not any(g.role == Role.GYM_OWNER for g in grants):
        _require_another_owner(session, membership)
    _replace_assignments(session, membership, grants)
    session.commit()
    identity.log_event("roles_changed", membership.user_id, tenant_id)
    return membership


def set_user_active(
    session: Session, context: TenantContext, membership_id: uuid.UUID, active: bool
) -> TenantMembership:
    """Affects this gym only; the person's account and other gyms are untouched."""
    context = _lock_and_recheck(session, context)
    tenant_id = context.tenant.id
    membership = get_user(session, tenant_id, membership_id)
    _require_may_manage(context, [a.role for a in membership.assignments])
    if active:
        if membership.status == MembershipStatus.INACTIVE:
            # Someone who never accepted goes back to "invited", not straight to "active".
            membership.status = (
                MembershipStatus.ACTIVE if membership.accepted_at else MembershipStatus.INVITED
            )
    else:
        if _is_active_owner(membership):
            _require_another_owner(session, membership)
        membership.status = MembershipStatus.INACTIVE
        identity.revoke_tokens(session, TokenPurpose.INVITATION, membership_id=membership.id)
    session.commit()
    event = "user_activated" if active else "user_deactivated"
    identity.log_event(event, membership.user_id, tenant_id)
    return membership


def accept_invitation(session: Session, token: str, password: str | None) -> None:
    """A new account sets its password here. An existing password is never replaced."""
    found = identity.peek_token(session, token, TokenPurpose.INVITATION)
    membership = session.get_one(TenantMembership, found.membership_id)
    tenant = lock_tenant(session, membership.tenant_id)
    record = identity.consume_token(session, token, TokenPurpose.INVITATION)
    session.refresh(membership)
    user = session.get_one(User, record.user_id, with_for_update=True)
    if (
        membership.status != MembershipStatus.INVITED
        or user.status != UserStatus.ACTIVE
        or tenant.status == TenantStatus.DEACTIVATED
    ):
        raise identity.invalid_link()
    if user.password_hash is None:
        if password is None:
            raise ConflictError(
                "Choose a password to finish creating your account.", code="password_required"
            )
        user.password_hash = hash_password(password)
    membership.status = MembershipStatus.ACTIVE
    membership.accepted_at = identity.now()
    user_id, tenant_id = user.id, tenant.id
    session.commit()
    identity.log_event("invitation_accepted", user_id, tenant_id)
