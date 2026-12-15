"""Member endpoints. People limited to a branch see only members whose home branch it is."""

import uuid
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Response

from app.api.deps import DbSession, NotifierDep, PageNumber, PageSize, require_in_any_branch
from app.api.v1.member_schemas import (
    DocumentOut,
    MemberEventOut,
    MemberOut,
    MemberStatusIn,
    MemberSummaryOut,
    RegisterMemberIn,
    UpdateMemberIn,
)
from app.api.v1.portal_schemas import PortalAccessOut
from app.core import uploads
from app.core.errors import ForbiddenError
from app.core.responses import DataResponse, PageMeta, PageResponse
from app.modules.access import service as access
from app.modules.access.permissions import Permission
from app.modules.identity.service import log_event
from app.modules.members import service as members
from app.modules.members.models import Member, MemberStatus

router = APIRouter(prefix="/tenants/{tenant_id}/members", tags=["members"])

Read = Annotated[access.TenantContext, require_in_any_branch(Permission.MEMBER_READ)]
Manage = Annotated[access.TenantContext, require_in_any_branch(Permission.MEMBER_MANAGE)]


def _actor(context: access.TenantContext) -> members.Actor:
    return members.Actor(context.user.id, context.membership.full_name)


def _find(db: DbSession, context: access.TenantContext, member_id: uuid.UUID, permission) -> Member:
    """404 if the person may not see the member; 403 if they see it but may not do this."""
    read_scope = context.branch_scope(Permission.MEMBER_READ)
    member = members.get_member(db, context.tenant.id, member_id, read_scope)
    if not context.has(permission, member.home_branch_id):
        raise ForbiddenError("You do not have permission to do this.")
    return member


def _member(member: Member) -> DataResponse[MemberOut]:
    return DataResponse(data=MemberOut.model_validate(member))


@router.get("", response_model=PageResponse[MemberSummaryOut])
def list_members(
    context: Read,
    db: DbSession,
    q: Annotated[str | None, Query(max_length=100)] = None,
    status: MemberStatus | None = None,
    branch_id: uuid.UUID | None = None,
    sort: Literal["name", "number", "joined"] = "name",
    order: Literal["asc", "desc"] = "asc",
    page: PageNumber = 1,
    page_size: PageSize = 20,
):
    items, total = members.search(
        db,
        context.tenant,
        context.branch_scope(Permission.MEMBER_READ),
        query=q,
        status=status,
        branch_id=branch_id,
        sort=sort,
        descending=order == "desc",
        page=page,
        page_size=page_size,
    )
    return PageResponse(
        data=[MemberSummaryOut.model_validate(m) for m in items],
        meta=PageMeta(page=page, page_size=page_size, total=total),
    )


@router.post("", status_code=201, response_model=DataResponse[MemberOut])
def register_member(body: RegisterMemberIn, context: Manage, db: DbSession):
    if body.status not in (MemberStatus.PROSPECT, MemberStatus.ACTIVE):
        raise ForbiddenError("A new member is a prospect or active.")
    values = body.model_dump(exclude={"confirm_possible_duplicate"})
    member = members.register(
        db,
        context.tenant.id,
        _actor(context),
        values,
        context.branch_scope(Permission.MEMBER_MANAGE),
        confirm_possible_duplicate=body.confirm_possible_duplicate,
    )
    return _member(member)


@router.get("/{member_id}", response_model=DataResponse[MemberOut])
def get_member(member_id: uuid.UUID, context: Read, db: DbSession):
    return _member(_find(db, context, member_id, Permission.MEMBER_READ))


@router.patch("/{member_id}", response_model=DataResponse[MemberOut])
def update_member(member_id: uuid.UUID, body: UpdateMemberIn, context: Manage, db: DbSession):
    _find(db, context, member_id, Permission.MEMBER_MANAGE)
    member = members.update_member(
        db,
        context.tenant.id,
        member_id,
        _actor(context),
        body.model_dump(exclude_unset=True),
        context.branch_scope(Permission.MEMBER_MANAGE),
    )
    return _member(member)


@router.post("/{member_id}/status", response_model=DataResponse[MemberOut])
def change_status(member_id: uuid.UUID, body: MemberStatusIn, context: Manage, db: DbSession):
    found = _find(db, context, member_id, Permission.MEMBER_MANAGE)
    member = members.change_status(
        db,
        context.tenant.id,
        member_id,
        _actor(context),
        body.status,
        body.reason or None,
        context.branch_scope(Permission.MEMBER_MANAGE),
        may_restrict=context.has(Permission.MEMBER_ADMIN, found.home_branch_id),
    )
    return _member(member)


def _portal(db: DbSession, member: Member) -> DataResponse[PortalAccessOut]:
    status = access.portal_status(db, member.membership_id)
    return DataResponse(data=PortalAccessOut(status=status, email=member.email))


@router.get("/{member_id}/portal", response_model=DataResponse[PortalAccessOut])
def portal_access(member_id: uuid.UUID, context: Read, db: DbSession):
    return _portal(db, _find(db, context, member_id, Permission.MEMBER_READ))


@router.post("/{member_id}/portal/invite", response_model=DataResponse[PortalAccessOut])
def invite_to_portal(member_id: uuid.UUID, context: Manage, db: DbSession, notifier: NotifierDep):
    """Emails the member a link to choose a password. Sends it again if one is pending."""
    member = _find(db, context, member_id, Permission.MEMBER_MANAGE)
    access.invite_to_portal(db, notifier, context, member)
    return _portal(db, member)


@router.post("/{member_id}/portal/revoke", response_model=DataResponse[PortalAccessOut])
def revoke_portal(member_id: uuid.UUID, context: Manage, db: DbSession):
    member = _find(db, context, member_id, Permission.MEMBER_MANAGE)
    access.revoke_portal(db, context, member)
    return _portal(db, member)


@router.get("/{member_id}/history", response_model=PageResponse[MemberEventOut])
def member_history(
    member_id: uuid.UUID,
    context: Read,
    db: DbSession,
    page: PageNumber = 1,
    page_size: PageSize = 20,
):
    member = _find(db, context, member_id, Permission.MEMBER_READ)
    items, total = members.history(db, member, page, page_size)
    return PageResponse(
        data=[MemberEventOut.model_validate(e) for e in items],
        meta=PageMeta(page=page, page_size=page_size, total=total),
    )


# --- photo -------------------------------------------------------------------------------


@router.put("/{member_id}/photo", status_code=204)
def put_photo(
    member_id: uuid.UUID,
    context: Manage,
    data: Annotated[
        bytes, Depends(uploads.limited_body(members.PHOTO_MAX_BYTES, "image_too_large"))
    ],
    db: DbSession,
):
    member = _find(db, context, member_id, Permission.MEMBER_MANAGE)
    members.save_photo(db, member, _actor(context), data)


@router.get("/{member_id}/photo")
def get_photo(member_id: uuid.UUID, context: Read, db: DbSession):
    photo = members.get_photo(db, _find(db, context, member_id, Permission.MEMBER_READ))
    return Response(photo.data, media_type=photo.content_type, headers=uploads.SAFE_FILE_HEADERS)


@router.delete("/{member_id}/photo", status_code=204)
def delete_photo(member_id: uuid.UUID, context: Manage, db: DbSession):
    member = _find(db, context, member_id, Permission.MEMBER_MANAGE)
    members.delete_photo(db, member, _actor(context))


# --- documents (identity proof, medical certificates: not for every reader) ---------------


@router.get("/{member_id}/documents", response_model=DataResponse[list[DocumentOut]])
def list_documents(member_id: uuid.UUID, context: Manage, db: DbSession):
    member = _find(db, context, member_id, Permission.MEMBER_MANAGE)
    documents = members.list_documents(db, member)
    return DataResponse(data=[DocumentOut.model_validate(d) for d in documents])


@router.post("/{member_id}/documents", status_code=201, response_model=DataResponse[DocumentOut])
def add_document(
    member_id: uuid.UUID,
    context: Manage,
    data: Annotated[
        bytes, Depends(uploads.limited_body(members.DOCUMENT_MAX_BYTES, "file_too_large"))
    ],
    db: DbSession,
    document_type_id: uuid.UUID,
    name: Annotated[str, Query(min_length=1, max_length=200)],
):
    member = _find(db, context, member_id, Permission.MEMBER_MANAGE)
    document = members.add_document(db, member, _actor(context), document_type_id, name, data)
    return DataResponse(data=DocumentOut.model_validate(document))


@router.get("/{member_id}/documents/{document_id}")
def download_document(member_id: uuid.UUID, document_id: uuid.UUID, context: Manage, db: DbSession):
    member = _find(db, context, member_id, Permission.MEMBER_MANAGE)
    document = members.get_document(db, member, document_id)
    log_event("member_document_downloaded", context.user.id, context.tenant.id)
    disposition = f"attachment; filename*=UTF-8''{quote(document.name, safe='')}"
    return Response(
        document.data,
        media_type=document.content_type,
        headers=uploads.SAFE_FILE_HEADERS | {"Content-Disposition": disposition},
    )


@router.delete("/{member_id}/documents/{document_id}", status_code=204)
def delete_document(member_id: uuid.UUID, document_id: uuid.UUID, context: Manage, db: DbSession):
    member = _find(db, context, member_id, Permission.MEMBER_ADMIN)
    members.delete_document(db, member, _actor(context), document_id)
