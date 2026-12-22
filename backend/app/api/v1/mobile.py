"""The members' phone app, and the staff side of its gate tags.

The phone uses its own bearer token, not the web session cookie. It carries no Origin header, so
the cross-site check does not apply, and it cannot reach anything but the routes below.
"""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, EmailStr, StringConstraints

from app.api.deps import DbSession, require_in_any_branch
from app.api.v1.schemas import Input, Password
from app.core.config import get_settings
from app.core.errors import UnauthorizedError
from app.core.responses import DataResponse
from app.modules.access import service as access
from app.modules.access.permissions import Permission
from app.modules.identity.models import User
from app.modules.mobile import service
from app.modules.mobile.models import AppToken, GateTag

router = APIRouter(tags=["phone app"])

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


# --- the phone ---------------------------------------------------------------------------


class AppSignInIn(Input):
    email: EmailStr
    password: Password
    device_name: Name = "Phone"


class AppSignedInOut(BaseModel):
    token: str
    expires_at: str
    full_name: str
    gyms: list[dict]


class TapIn(Input):
    code: Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=100)]
    via: Literal["nfc", "qr"] = "nfc"  # how the member read the gate code


class TapOut(BaseModel):
    result: str
    gym: str
    branch: str
    first_name: str
    time: str | None
    reason: str | None
    code: str | None


class AppMeOut(BaseModel):
    full_name: str
    gyms: list[dict]


def _bearer(request: Request) -> str:
    scheme, _, value = request.headers.get("authorization", "").partition(" ")
    return value.strip() if scheme.lower() == "bearer" else ""


def current_phone(request: Request, db: DbSession) -> tuple[User, AppToken]:
    found = service.authenticate(db, _bearer(request))
    if found is None:
        raise UnauthorizedError("Sign in again.", code="not_authenticated")
    return found


Phone = Annotated[tuple[User, AppToken], Depends(current_phone)]


@router.post("/auth/app-sign-in", response_model=DataResponse[AppSignedInOut])
def app_sign_in(body: AppSignInIn, db: DbSession):
    user, secret, token = service.sign_in(
        db, body.email, body.password.get_secret_value(), body.device_name
    )
    return DataResponse(
        data=AppSignedInOut(
            token=secret,
            expires_at=token.expires_at.isoformat(),
            full_name=user.full_name,
            gyms=service.sees(db, user),
        )
    )


@router.get("/app/me", response_model=DataResponse[AppMeOut])
def app_me(phone: Phone, db: DbSession):
    user, _ = phone
    return DataResponse(data=AppMeOut(full_name=user.full_name, gyms=service.sees(db, user)))


@router.post("/app/check-in", response_model=DataResponse[TapOut])
def app_check_in(body: TapIn, phone: Phone, db: DbSession):
    user, token = phone
    done = service.tap(db, user, token, body.code, via=body.via)
    return DataResponse(data=TapOut(**done.__dict__))


@router.post("/app/sign-out", status_code=204)
def app_sign_out(phone: Phone, db: DbSession) -> None:
    service.sign_out(db, phone[1])


# --- staff: gate tags --------------------------------------------------------------------

Staff = Annotated[access.TenantContext, require_in_any_branch(Permission.BRANCH_CONFIGURE)]
TAGS = "/tenants/{tenant_id}/branches/{branch_id}/gate-tags"


class TagIn(Input):
    name: Name


class TagOut(BaseModel):
    id: uuid.UUID
    name: str
    created_by_name: str
    created_at: str
    last_used_at: str | None
    retired_at: str | None


class NewTagOut(TagOut):
    link: str  # write this to the tag; it is not shown again


def _tag(t: GateTag) -> dict:
    return {
        "id": t.id,
        "name": t.name,
        "created_by_name": t.created_by_name,
        "created_at": t.created_at.isoformat(),
        "last_used_at": t.last_used_at.isoformat() if t.last_used_at else None,
        "retired_at": t.retired_at.isoformat() if t.retired_at else None,
    }


@router.get(TAGS, response_model=DataResponse[list[TagOut]])
def list_tags(branch_id: uuid.UUID, context: Staff, db: DbSession):
    return DataResponse(data=[TagOut(**_tag(t)) for t in service.list_tags(db, context, branch_id)])


@router.post(TAGS, status_code=201, response_model=DataResponse[NewTagOut])
def create_tag(branch_id: uuid.UUID, body: TagIn, context: Staff, db: DbSession):
    tag, code = service.create_tag(db, context, branch_id, body.name)
    link = f"{get_settings().nfc_tag_link}?c={code}"
    return DataResponse(data=NewTagOut(**_tag(tag), link=link))


@router.post(TAGS + "/{tag_id}/retire", response_model=DataResponse[TagOut])
def retire_tag(branch_id: uuid.UUID, tag_id: uuid.UUID, context: Staff, db: DbSession):
    return DataResponse(data=TagOut(**_tag(service.retire_tag(db, context, branch_id, tag_id))))
