"""Issuing and checking access tokens, confirming changes, and the audit of tool calls.

A token carries no permissions of its own: every call is checked against what its owner may do
at that moment, so removing a role or suspending a gym takes effect at once.
"""

import datetime as dt
import secrets
import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, ConflictError, ForbiddenError, NotFoundError
from app.modules.access import service as access
from app.modules.access.models import TenantMembership
from app.modules.access.permissions import Permission, Role
from app.modules.agents.models import AccessToken, PendingAction, ToolCall
from app.modules.identity.models import User, UserStatus
from app.modules.identity.security import hash_token
from app.modules.identity.service import now
from app.modules.tenants import service as tenants

PREFIX = "gfm_"
MAX_ACTIVE_TOKENS = 5
MAX_DAYS = 90
CALLS_PER_MINUTE = 60
CONFIRM_WITHIN = dt.timedelta(minutes=5)


@dataclass(frozen=True)
class Caller:
    token_id: uuid.UUID | None  # None: signed in to the web app, using the assistant
    allow_writes: bool
    context: access.TenantContext


def _is_staff(context: access.TenantContext) -> bool:
    return any(grant.role != Role.MEMBER for grant in context.grants)


def require_staff(context: access.TenantContext) -> None:
    if not _is_staff(context):
        raise ForbiddenError("Access tokens are for gym staff.")


def has_ai_access(membership: TenantMembership) -> bool:
    """Owners always; other staff only once an owner has turned it on for them."""
    roles = {a.role for a in membership.assignments}
    if not roles - {Role.MEMBER}:
        return False
    return Role.GYM_OWNER in roles or membership.ai_access


def may_use_ai_access(context: access.TenantContext) -> bool:
    return has_ai_access(context.membership)


def require_ai_access(context: access.TenantContext) -> None:
    if not may_use_ai_access(context):
        raise ForbiddenError(
            "AI access is not turned on for you. Ask the gym owner.", code="ai_access_off"
        )


def set_ai_access(
    session: Session, context: access.TenantContext, membership_id: uuid.UUID, enabled: bool
) -> TenantMembership:
    """Only an owner decides. Turning it off ends the person's tokens at once."""
    if not context.is_owner:
        raise ForbiddenError("Only an owner can change AI access.")
    tenants.get_tenant(session, context.tenant.id, lock=True)
    person = session.scalars(
        select(TenantMembership).where(
            TenantMembership.tenant_id == context.tenant.id, TenantMembership.id == membership_id
        )
    ).one_or_none()
    if person is None or not any(a.role != Role.MEMBER for a in person.assignments):
        raise NotFoundError("Staff member not found.")
    person.ai_access = enabled
    if not enabled:
        for token in session.scalars(
            _active(select(AccessToken).where(AccessToken.membership_id == person.id))
        ):
            token.revoked_at, token.revoked_by_name = now(), context.membership.full_name
    session.commit()
    return person


def _active(query):
    return query.where(AccessToken.revoked_at.is_(None), AccessToken.expires_at > now())


def create_token(
    session: Session,
    context: access.TenantContext,
    *,
    name: str,
    days: int,
    allow_writes: bool,
) -> tuple[AccessToken, str]:
    """The secret is returned here once and cannot be read again."""
    require_ai_access(context)
    tenants.get_tenant(session, context.tenant.id, lock=True)
    mine = _active(
        select(func.count())
        .select_from(AccessToken)
        .where(AccessToken.membership_id == context.membership.id)
    )
    if session.scalar(mine) >= MAX_ACTIVE_TOKENS:
        raise ConflictError(
            f"You already have {MAX_ACTIVE_TOKENS} active tokens. Revoke one first.",
            code="too_many_tokens",
        )
    secret = PREFIX + secrets.token_urlsafe(32)
    current = now()
    token = AccessToken(
        tenant_id=context.tenant.id,
        membership_id=context.membership.id,
        name=name,
        token_hash=hash_token(secret),
        allow_writes=allow_writes,
        issued_at=current,
        expires_at=current + dt.timedelta(days=days),
    )
    session.add(token)
    session.commit()
    return token, secret


def sees_all(context: access.TenantContext) -> bool:
    return context.has(Permission.USER_MANAGE)


def list_tokens(
    session: Session, context: access.TenantContext
) -> list[tuple[AccessToken, TenantMembership]]:
    """Your own; an owner or gym-wide admin sees everyone's."""
    query = (
        select(AccessToken, TenantMembership)
        .join(TenantMembership, TenantMembership.id == AccessToken.membership_id)
        .where(AccessToken.tenant_id == context.tenant.id)
        .order_by(AccessToken.issued_at.desc())
        .limit(100)
    )
    if not sees_all(context):
        query = query.where(AccessToken.membership_id == context.membership.id)
    return [(token, owner) for token, owner in session.execute(query)]


def revoke_token(session: Session, context: access.TenantContext, token_id: uuid.UUID) -> None:
    query = select(AccessToken).where(
        AccessToken.tenant_id == context.tenant.id, AccessToken.id == token_id
    )
    if not sees_all(context):
        query = query.where(AccessToken.membership_id == context.membership.id)
    token = session.scalars(query).one_or_none()
    if token is None:
        raise NotFoundError("Token not found.")
    if token.revoked_at is None:
        token.revoked_at, token.revoked_by_name = now(), context.membership.full_name
    session.commit()


def authenticate(session: Session, secret: str) -> Caller | None:
    """None for anything that should not be let in, without saying which."""
    if not secret.startswith(PREFIX):
        return None
    row = session.execute(
        select(AccessToken, User)
        .join(TenantMembership, TenantMembership.id == AccessToken.membership_id)
        .join(User, User.id == TenantMembership.user_id)
        .where(AccessToken.token_hash == hash_token(secret))
    ).one_or_none()
    if row is None:
        return None
    token, user = row
    current = now()
    changed = user.credentials_changed_at
    if (
        token.revoked_at is not None
        or token.expires_at <= current
        or user.status != UserStatus.ACTIVE
        or (changed is not None and token.issued_at <= changed)
    ):
        return None
    try:
        context = access.resolve_context(session, user, token.tenant_id)
    except AppError:
        return None  # no longer a user of the gym, or the gym is not active
    if not may_use_ai_access(context):
        return None  # turned off since the token was made
    return Caller(token.id, token.allow_writes, context)


def check_rate(session: Session, caller: Caller) -> None:
    source = (
        ToolCall.token_id == caller.token_id
        if caller.token_id
        else ToolCall.token_id.is_(None) & (ToolCall.membership_id == caller.context.membership.id)
    )
    recent = session.scalar(
        select(func.count())
        .select_from(ToolCall)
        .where(
            source,
            ToolCall.occurred_at > now() - dt.timedelta(minutes=1),
        )
    )
    if recent >= CALLS_PER_MINUTE:
        raise ConflictError("Too many requests. Wait a minute.", code="rate_limited")


def record(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    token_id: uuid.UUID | None,
    membership_id: uuid.UUID,
    actor_name: str,
    tool: str,
    arguments: dict,
    outcome: str,
    error_code: str | None,
) -> None:
    current = now()
    session.add(
        ToolCall(
            tenant_id=tenant_id,
            token_id=token_id,
            membership_id=membership_id,
            actor_name=actor_name,
            tool=tool,
            arguments=arguments,
            outcome=outcome,
            error_code=error_code,
            occurred_at=current,
        )
    )
    if token_id:
        session.get_one(AccessToken, token_id).last_used_at = current
    session.commit()


def calls(
    session: Session, context: access.TenantContext, page: int, page_size: int
) -> tuple[list[ToolCall], int]:
    where = [ToolCall.tenant_id == context.tenant.id]
    if not sees_all(context):
        where.append(ToolCall.membership_id == context.membership.id)
    total = session.scalar(select(func.count()).select_from(ToolCall).where(*where))
    rows = session.scalars(
        select(ToolCall)
        .where(*where)
        .order_by(ToolCall.occurred_at.desc(), ToolCall.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(rows), total


def propose(session: Session, caller: Caller, tool: str, arguments: dict) -> str:
    code = secrets.token_urlsafe(12)
    session.add(
        PendingAction(
            tenant_id=caller.context.tenant.id,
            token_id=caller.token_id,
            membership_id=caller.context.membership.id,
            code_hash=hash_token(code),
            tool=tool,
            arguments=arguments,
            expires_at=now() + CONFIRM_WITHIN,
        )
    )
    session.commit()
    return code


def confirm(session: Session, caller: Caller, code: str, tool: str, arguments: dict) -> None:
    """Uses up the code. It must be for this token, this tool and exactly these arguments."""
    found = session.scalars(
        select(PendingAction).where(PendingAction.code_hash == hash_token(code)).with_for_update()
    ).one_or_none()
    if (
        found is None
        or found.token_id != caller.token_id
        or found.membership_id != caller.context.membership.id
        or found.tool != tool
        or found.arguments != arguments
        or found.used_at is not None
        or found.expires_at <= now()
    ):
        raise ConflictError(
            "That confirmation is not valid. Call again without a code to get a new one.",
            code="invalid_confirmation",
        )
    found.used_at = now()
    session.commit()
