"""Sign-in, sign-out, passwords and invitation acceptance."""

from fastapi import APIRouter, Response

from app.api.deps import SESSION_COOKIE, CurrentAuth, DbSession, NotifierDep
from app.api.v1.schemas import (
    AcceptInvitationIn,
    ChangePasswordIn,
    GymRoleOut,
    LoginIn,
    MeOut,
    MyGymOut,
    ResetConfirmIn,
    ResetRequestIn,
    TenantOut,
)
from app.core.config import get_settings
from app.core.responses import DataResponse
from app.modules.access import service as access
from app.modules.agents import service as agents
from app.modules.identity import service as identity
from app.modules.identity.models import User

router = APIRouter(prefix="/auth", tags=["auth"])


def _me(db: DbSession, user: User) -> MeOut:
    return MeOut(
        email=user.email,
        full_name=user.full_name,
        is_platform_admin=user.is_platform_admin,
        gyms=[
            MyGymOut(
                tenant=TenantOut.model_validate(tenant),
                roles=[GymRoleOut.of(a.role, a.branch_id) for a in membership.assignments],
                ai_access=agents.has_ai_access(membership),
            )
            for tenant, membership in access.list_memberships(db, user.id)
        ],
    )


def _cookie_options() -> dict:
    return {
        "httponly": True,
        "samesite": "lax",
        "secure": get_settings().environment == "production",
        "path": "/",
    }


@router.post("/login", response_model=DataResponse[MeOut])
def login(body: LoginIn, response: Response, db: DbSession):
    user, token = identity.login(db, body.email, body.password.get_secret_value())
    max_age = get_settings().session_absolute_hours * 3600
    response.set_cookie(SESSION_COOKIE, token, max_age=max_age, **_cookie_options())
    return DataResponse(data=_me(db, user))


@router.post("/logout", status_code=204)
def logout(auth: CurrentAuth, response: Response, db: DbSession):
    identity.logout(db, auth.session)
    response.delete_cookie(SESSION_COOKIE, **_cookie_options())


@router.get("/me", response_model=DataResponse[MeOut])
def me(auth: CurrentAuth, db: DbSession):
    return DataResponse(data=_me(db, auth.user))


@router.post("/change-password", status_code=204)
def change_password(body: ChangePasswordIn, auth: CurrentAuth, db: DbSession):
    identity.change_password(
        db,
        auth.user,
        auth.session,
        body.current_password.get_secret_value(),
        body.new_password.get_secret_value(),
    )


@router.post("/password-reset/request", status_code=202)
def request_reset(body: ResetRequestIn, db: DbSession, notifier: NotifierDep):
    identity.request_password_reset(db, notifier, body.email)


@router.post("/password-reset/confirm", status_code=204)
def confirm_reset(body: ResetConfirmIn, db: DbSession):
    identity.confirm_password_reset(
        db, body.token.get_secret_value(), body.new_password.get_secret_value()
    )


@router.post("/invitations/accept", status_code=204)
def accept_invitation(body: AcceptInvitationIn, db: DbSession):
    password = body.password.get_secret_value() if body.password else None
    access.accept_invitation(db, body.token.get_secret_value(), password)
