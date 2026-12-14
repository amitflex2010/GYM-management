"""Reminder settings and history for a gym, and the scheduler's endpoint."""

import datetime as dt
import hmac
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from app.api.deps import (
    DbSession,
    PageNumber,
    PageSize,
    require_gym_wide,
    require_in_any_branch,
)
from app.api.v1.schemas import Input, Output
from app.core import email as mail
from app.core.config import get_settings
from app.core.errors import AppError, ForbiddenError, UnauthorizedError
from app.core.responses import DataResponse, PageMeta, PageResponse
from app.modules.access import service as access
from app.modules.access.permissions import Permission
from app.modules.members import service as members
from app.modules.members.models import Member
from app.modules.notifications import service as notifications
from app.modules.notifications.models import Kind, Status

router = APIRouter(tags=["notifications"])

Manager = Annotated[access.TenantContext, require_gym_wide(Permission.CONFIG_MANAGE)]
Reader = Annotated[access.TenantContext, require_in_any_branch(Permission.MEMBER_READ)]

GYM = "/tenants/{tenant_id}"


class SettingsBody(Input):
    membership_expiry: bool
    expiry_days: Annotated[
        list[Annotated[int, Field(ge=0, le=60)]], Field(min_length=1, max_length=4)
    ]
    payment_due: bool
    payment_grace_days: Annotated[int, Field(ge=0, le=90)]
    payment_repeat_days: Annotated[int, Field(ge=1, le=90)]
    class_updates: bool


class SettingsOut(BaseModel):
    membership_expiry: bool
    expiry_days: list[int]
    payment_due: bool
    payment_grace_days: int
    payment_repeat_days: int
    class_updates: bool
    email_configured: bool
    last_checked: dict[str, dt.datetime]  # when the scheduler last ran each kind


class NotificationOut(Output):
    id: uuid.UUID
    member_id: uuid.UUID
    member_name: str = ""
    kind: str
    subject: str
    status: str
    attempts: int
    error_code: str | None
    created_at: dt.datetime
    sent_at: dt.datetime | None


class RemindersBody(Input):
    enabled: bool


class RemindersOut(BaseModel):
    enabled: bool
    has_email: bool


class RunIn(Input):
    kind: Kind


class RunOut(Output):
    kind: str
    queued: int
    sent: int
    failed: int
    cancelled: int


def _settings(db: DbSession, tenant_id: uuid.UUID) -> DataResponse[SettingsOut]:
    row = notifications.settings_for(db, tenant_id)
    return DataResponse(
        data=SettingsOut(
            **{name: getattr(row, name) for name in notifications.DEFAULTS},
            email_configured=mail.is_configured(),
            last_checked=notifications.last_runs(db),
        )
    )


@router.get(f"{GYM}/notification-settings", response_model=DataResponse[SettingsOut])
def get_notification_settings(context: Manager, db: DbSession):
    return _settings(db, context.tenant.id)


@router.put(f"{GYM}/notification-settings", response_model=DataResponse[SettingsOut])
def put_notification_settings(body: SettingsBody, context: Manager, db: DbSession):
    values = body.model_dump()
    values["expiry_days"] = sorted(set(values["expiry_days"]), reverse=True)
    notifications.save_settings(db, context.tenant.id, values)
    return _settings(db, context.tenant.id)


@router.get(f"{GYM}/notifications", response_model=PageResponse[NotificationOut])
def list_notifications(
    context: Manager,
    db: DbSession,
    status: Status | None = None,
    page: PageNumber = 1,
    page_size: PageSize = 20,
):
    rows, total = notifications.list_notifications(db, context.tenant.id, status, page, page_size)
    data = []
    for row in rows:
        out = NotificationOut.model_validate(row)
        out.member_name = db.get_one(Member, row.member_id).full_name
        data.append(out)
    return PageResponse(data=data, meta=PageMeta(page=page, page_size=page_size, total=total))


@router.post(f"{GYM}/notifications/{{notification_id}}/retry", status_code=204)
def retry_notification(notification_id: uuid.UUID, context: Manager, db: DbSession) -> None:
    notifications.retry(db, context.tenant.id, notification_id)


def _member(context: access.TenantContext, db: DbSession, member_id: uuid.UUID) -> Member:
    scope = context.branch_scope(Permission.MEMBER_READ)
    return members.get_member(db, context.tenant.id, member_id, scope)


@router.get(f"{GYM}/members/{{member_id}}/reminders", response_model=DataResponse[RemindersOut])
def get_reminders(member_id: uuid.UUID, context: Reader, db: DbSession):
    member = _member(context, db, member_id)
    enabled = notifications.wants_reminders(db, context.tenant.id, member.id)
    return DataResponse(data=RemindersOut(enabled=enabled, has_email=bool(member.email)))


@router.put(f"{GYM}/members/{{member_id}}/reminders", response_model=DataResponse[RemindersOut])
def put_reminders(member_id: uuid.UUID, body: RemindersBody, context: Reader, db: DbSession):
    member = _member(context, db, member_id)
    if not context.has(Permission.MEMBER_MANAGE, member.home_branch_id):
        raise ForbiddenError("You do not have permission to do this.")
    has_email = bool(member.email)
    notifications.set_reminders(db, context.tenant.id, member.id, body.enabled)
    return DataResponse(data=RemindersOut(enabled=body.enabled, has_email=has_email))


def _require_scheduler(request: Request) -> None:
    expected = get_settings().automation_key.get_secret_value()
    scheme, _, given = request.headers.get("authorization", "").partition(" ")
    # A short key is treated as none: it could be guessed.
    if len(expected) < 32 or scheme.lower() != "bearer":
        raise UnauthorizedError("Not allowed.", code="not_authenticated")
    if not hmac.compare_digest(given.encode(), expected.encode()):
        raise UnauthorizedError("Not allowed.", code="not_authenticated")


def get_sender(request: Request) -> notifications.Send:
    if not mail.is_configured():
        raise AppError("Email is not set up on this server.", code="email_not_configured")
    return mail.send


@router.post(
    "/automation/run",
    response_model=DataResponse[RunOut],
    dependencies=[Depends(_require_scheduler)],
)
def run_automation(
    body: RunIn, db: DbSession, send: Annotated[notifications.Send, Depends(get_sender)]
):
    """Queues and sends what is due, for every gym that switched this kind on."""
    record = notifications.run(db, body.kind, send)
    return DataResponse(data=RunOut.model_validate(record))
