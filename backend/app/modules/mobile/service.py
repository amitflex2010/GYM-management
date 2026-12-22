"""The members' phone app: gate tags, phone sign-ins, and the tap that checks a member in.

A phone token can do two things: check the signed-in member in at a gate tag, and say who they
are. Eligibility is not decided here; the tap goes through the one check-in rule (ADR 7), and a
phone can never admit someone that rule refuses.
"""

import datetime as dt
import secrets
import threading
import time
import uuid
from collections import defaultdict, deque
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import (
    AppError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
)
from app.modules.access import service as access
from app.modules.access.permissions import Permission
from app.modules.attendance import service as attendance
from app.modules.attendance.models import Source
from app.modules.identity import service as identity
from app.modules.identity.models import User, UserStatus
from app.modules.identity.security import hash_token
from app.modules.members import service as members
from app.modules.members.models import Member, MemberStatus
from app.modules.mobile.models import AppToken, GateTag
from app.modules.tenants import service as tenants

TAG_PREFIX = "gft_"
TOKEN_PREFIX = "gma_"
TOKEN_DAYS = 90
MAX_PHONES = 5
MAX_TAGS_PER_BRANCH = 5
TAPS_PER_MINUTE_PER_PHONE = 12
TAPS_PER_MINUTE_PER_TAG = 240

_taps: dict[str, deque[float]] = defaultdict(deque)
_taps_lock = threading.Lock()


def _within_limit(key: str, limit: int) -> bool:
    """A sliding minute, kept in this process. It slows down a stuck or abusive phone; the
    duplicate-check-in window is what keeps a repeated tap harmless."""
    current = time.monotonic()
    with _taps_lock:
        window = _taps[key]
        while window and window[0] <= current - 60:
            window.popleft()
        if len(window) >= limit:
            return False
        window.append(current)
        return True


# --- gate tags (staff) -------------------------------------------------------------------


def _require_at(context: access.TenantContext, branch_id: uuid.UUID) -> None:
    scope = context.branch_scope(Permission.BRANCH_READ)
    if scope is not None and branch_id not in scope:
        raise NotFoundError("Branch not found.")
    if not context.has(Permission.BRANCH_CONFIGURE, branch_id):
        raise ForbiddenError("You do not have permission to do this.")


def create_tag(
    session: Session, context: access.TenantContext, branch_id: uuid.UUID, name: str
) -> tuple[GateTag, str]:
    """The code is returned here once; only its hash is kept."""
    _require_at(context, branch_id)
    tenants.get_tenant(session, context.tenant.id, lock=True)
    tenants.get_branch(session, context.tenant.id, branch_id)
    active = session.scalar(
        select(func.count())
        .select_from(GateTag)
        .where(GateTag.branch_id == branch_id, GateTag.retired_at.is_(None))
    )
    if active >= MAX_TAGS_PER_BRANCH:
        raise ConflictError(
            f"This branch already has {MAX_TAGS_PER_BRANCH} active tags. Retire one first.",
            code="too_many_tags",
        )
    code = TAG_PREFIX + secrets.token_urlsafe(24)
    tag = GateTag(
        tenant_id=context.tenant.id,
        branch_id=branch_id,
        name=name,
        code_hash=hash_token(code),
        created_by_name=context.membership.full_name,
    )
    session.add(tag)
    session.commit()
    return tag, code


def list_tags(
    session: Session, context: access.TenantContext, branch_id: uuid.UUID
) -> list[GateTag]:
    _require_at(context, branch_id)
    return list(
        session.scalars(
            select(GateTag)
            .where(GateTag.tenant_id == context.tenant.id, GateTag.branch_id == branch_id)
            .order_by(GateTag.created_at.desc())
        )
    )


def retire_tag(
    session: Session, context: access.TenantContext, branch_id: uuid.UUID, tag_id: uuid.UUID
) -> GateTag:
    _require_at(context, branch_id)
    tag = session.scalars(
        select(GateTag).where(
            GateTag.tenant_id == context.tenant.id,
            GateTag.branch_id == branch_id,
            GateTag.id == tag_id,
        )
    ).one_or_none()
    if tag is None:
        raise NotFoundError("Tag not found.")
    if tag.retired_at is None:
        tag.retired_at = identity.now()
    session.commit()
    return tag


# --- phone sign-in -----------------------------------------------------------------------


def sign_in(
    session: Session, email: str, password: str, device_name: str
) -> tuple[User, str, AppToken]:
    """Same password rules and lockout as the web. The token is returned once."""
    user = identity.check_credentials(session, email, password)
    current = identity.now()
    open_ones = list(
        session.scalars(
            select(AppToken)
            .where(
                AppToken.user_id == user.id,
                AppToken.revoked_at.is_(None),
                AppToken.expires_at > current,
            )
            .order_by(AppToken.issued_at)
        )
    )
    for old in open_ones[: max(len(open_ones) - (MAX_PHONES - 1), 0)]:
        old.revoked_at = current  # the oldest phone makes room for this one
    secret = TOKEN_PREFIX + secrets.token_urlsafe(32)
    token = AppToken(
        user_id=user.id,
        token_hash=hash_token(secret),
        device_name=device_name,
        issued_at=current,
        expires_at=current + dt.timedelta(days=TOKEN_DAYS),
    )
    session.add(token)
    session.commit()
    identity.log_event("app_sign_in_succeeded", user.id)
    return user, secret, token


def authenticate(session: Session, secret: str) -> tuple[User, AppToken] | None:
    """None for anything that should not be let in, without saying which."""
    if not secret.startswith(TOKEN_PREFIX):
        return None
    row = session.execute(
        select(AppToken, User)
        .join(User, User.id == AppToken.user_id)
        .where(AppToken.token_hash == hash_token(secret))
    ).one_or_none()
    if row is None:
        return None
    token, user = row
    current = identity.now()
    changed = user.credentials_changed_at
    if (
        token.revoked_at is not None
        or token.expires_at <= current
        or user.status != UserStatus.ACTIVE
        or (changed is not None and token.issued_at <= changed)
    ):
        return None
    if token.last_used_at is None or current - token.last_used_at > dt.timedelta(minutes=1):
        token.last_used_at = current
        session.commit()
    return user, token


def sign_out(session: Session, token: AppToken) -> None:
    if token.revoked_at is None:
        token.revoked_at = identity.now()
    session.commit()


# --- the tap -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Tap:
    result: str  # checked_in, already_checked_in or refused
    gym: str
    branch: str
    first_name: str
    time: str | None  # the branch's clock
    reason: str | None
    code: str | None


def _tag(session: Session, code: str) -> GateTag:
    """The same answer for a code that never existed and one that was retired."""
    tag = None
    if code.startswith(TAG_PREFIX):
        tag = session.scalars(
            select(GateTag).where(GateTag.code_hash == hash_token(code))
        ).one_or_none()
    if tag is None or tag.retired_at is not None:
        raise NotFoundError("This tag is not recognised. Ask the front desk.", code="unknown_tag")
    return tag


def _me(session: Session, user: User, tenant_id: uuid.UUID) -> tuple[access.TenantContext, Member]:
    context = access.resolve_context(session, user, tenant_id)
    if not context.has_anywhere(Permission.PORTAL_SELF):
        raise ForbiddenError("This account is not a member of the gym.", code="not_a_member")
    member = session.scalars(
        select(Member).where(
            Member.tenant_id == tenant_id,
            Member.membership_id == context.membership.id,
            Member.status != MemberStatus.ARCHIVED,
        )
    ).one_or_none()
    if member is None:
        raise NotFoundError("No member record belongs to this sign-in.", code="not_a_member")
    return context, member


def tap(session: Session, user: User, token: AppToken, code: str, via: str = "nfc") -> Tap:
    if not _within_limit(f"phone:{token.id}", TAPS_PER_MINUTE_PER_PHONE):
        raise ConflictError("Too many taps. Wait a minute.", code="rate_limited")
    tag = _tag(session, code)
    if not _within_limit(f"tag:{tag.id}", TAPS_PER_MINUTE_PER_TAG):
        raise ConflictError("Too many taps at this gate. Wait a minute.", code="rate_limited")
    context, member = _me(session, user, tag.tenant_id)
    tenant, branch = context.tenant, tenants.get_branch(session, tag.tenant_id, tag.branch_id)
    first = member.full_name.split()[0] if member.full_name.split() else member.full_name
    seen = {"gym": tenant.name, "branch": branch.name, "first_name": first}
    try:
        visit, repeat = attendance.check_in(
            session,
            tenant.id,
            branch.id,
            member.id,
            members.Actor(user.id, member.full_name),
            source=Source.QR if via == "qr" else Source.NFC,
        )
    except AppError as refusal:
        if refusal.status_code != 409:
            raise
        session.rollback()
        return Tap("refused", time=None, reason=refusal.message, code=refusal.code, **seen)
    tag = session.get_one(GateTag, tag.id)
    tag.last_used_at = identity.now()
    session.commit()
    clock = visit.checked_in_at.astimezone(attendance.zone(tenant, branch))
    return Tap(
        "already_checked_in" if repeat else "checked_in",
        time=f"{clock:%H:%M}",
        reason=None,
        code=None,
        **seen,
    )


def sees(session: Session, user: User) -> list[dict]:
    """The gyms where this account is a member: just names, for the app's home line."""
    found = []
    for tenant, membership in access.list_memberships(session, user.id):
        if any(a.role == "member" for a in membership.assignments):
            found.append({"gym": tenant.name, "name": membership.full_name})
    return found
