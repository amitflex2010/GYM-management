"""Authentication and authorization dependencies. Every protected route uses one of these."""

import uuid
from dataclasses import dataclass
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ForbiddenError, UnauthorizedError
from app.db.session import get_session
from app.modules.access import service as access
from app.modules.access.permissions import Permission
from app.modules.identity import service as identity
from app.modules.identity.models import User, UserSession
from app.modules.identity.notifications import Notifier, get_notifier

SESSION_COOKIE = "gymflow_session"
_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

DbSession = Annotated[Session, Depends(get_session)]
NotifierDep = Annotated[Notifier, Depends(get_notifier)]
PageNumber = Annotated[int, Query(ge=1, le=100_000)]
PageSize = Annotated[int, Query(ge=1, le=100)]


def reject_cross_site_requests(request: Request) -> None:
    """CSRF defence: a browser always sends Origin on writes, and pages cannot forge it."""
    origin = request.headers.get("origin")
    if request.method in _SAFE_METHODS or origin is None:
        return
    allowed = origin == get_settings().frontend_url.rstrip("/")
    same_host = urlsplit(origin).netloc == request.headers.get("host")
    if not (allowed or same_host):
        raise ForbiddenError("Cross-site request refused.", code="cross_site_request")


@dataclass(frozen=True)
class Authenticated:
    user: User
    session: UserSession


def get_authenticated(request: Request, db: DbSession) -> Authenticated:
    token = request.cookies.get(SESSION_COOKIE)
    result = identity.authenticate(db, token) if token else None
    if result is None:
        raise UnauthorizedError("Sign in to continue.", code="not_authenticated")
    return Authenticated(*result)


CurrentAuth = Annotated[Authenticated, Depends(get_authenticated)]


def require_platform_admin(auth: CurrentAuth) -> User:
    if not auth.user.is_platform_admin:
        raise ForbiddenError("Platform administrator access is required.")
    return auth.user


def get_tenant_context(
    tenant_id: uuid.UUID, auth: CurrentAuth, db: DbSession
) -> access.TenantContext:
    return access.resolve_context(db, auth.user, tenant_id)


def require_gym_wide(permission: Permission):
    def check(
        context: Annotated[access.TenantContext, Depends(get_tenant_context)],
    ) -> access.TenantContext:
        if not context.has(permission):
            raise ForbiddenError("You do not have permission to do this.")
        return context

    return Depends(check)


def require_in_any_branch(permission: Permission):
    """The route must then limit its results to context.branch_scope(permission)."""

    def check(
        context: Annotated[access.TenantContext, Depends(get_tenant_context)],
    ) -> access.TenantContext:
        if not context.has_anywhere(permission):
            raise ForbiddenError("You do not have permission to do this.")
        return context

    return Depends(check)
