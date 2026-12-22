"""Member registration, profile, lifecycle, search, history and files.

`scope` is the set of home branches the actor may work with (None: every branch). A member
outside it does not exist for that actor. Writes lock the gym row, which serialises member
numbering and duplicate checks within a gym.
"""

import datetime as dt
import uuid
from dataclasses import dataclass
from zoneinfo import ZoneInfo

import phonenumbers
from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session

from app.core import uploads
from app.core.errors import AppError, ConflictError, ForbiddenError, NotFoundError
from app.modules.configuration.models import LookupCategory, LookupValue
from app.modules.identity.service import now
from app.modules.members.models import (
    Member,
    MemberDocument,
    MemberEvent,
    MemberPhoto,
    MemberStatus,
)
from app.modules.memberships.models import Subscription
from app.modules.tenants import service as tenants
from app.modules.tenants.models import BranchStatus, Tenant

PHOTO_MAX_BYTES = 1024 * 1024
DOCUMENT_MAX_BYTES = 5 * 1024 * 1024
MAX_DOCUMENTS = 20

Scope = set[uuid.UUID] | None

# Which status may follow which. Archived members can only be restored to inactive.
TRANSITIONS: dict[MemberStatus, frozenset[MemberStatus]] = {
    MemberStatus.PROSPECT: frozenset(
        {MemberStatus.ACTIVE, MemberStatus.INACTIVE, MemberStatus.ARCHIVED}
    ),
    MemberStatus.ACTIVE: frozenset({MemberStatus.INACTIVE, MemberStatus.SUSPENDED}),
    MemberStatus.INACTIVE: frozenset({MemberStatus.ACTIVE, MemberStatus.ARCHIVED}),
    MemberStatus.SUSPENDED: frozenset({MemberStatus.ACTIVE, MemberStatus.INACTIVE}),
    MemberStatus.ARCHIVED: frozenset({MemberStatus.INACTIVE}),
}
# Entering or leaving these needs the senior permission.
RESTRICTED_STATUSES = frozenset({MemberStatus.SUSPENDED, MemberStatus.ARCHIVED})


@dataclass(frozen=True)
class Actor:
    user_id: uuid.UUID
    name: str


def normalize_phone(raw: str, country_code: str | None) -> str:
    """E.164 where the number can be recognised, so one number has one spelling."""
    cleaned = "".join(c for c in raw if c.isdigit() or c == "+")
    try:
        parsed = phonenumbers.parse(cleaned, country_code)
        if phonenumbers.is_possible_number(parsed):
            return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
    except phonenumbers.NumberParseException:
        pass  # no country known and none given: keep the digits as typed
    digits = cleaned.lstrip("+")
    if not (digits.isdigit() and 5 <= len(digits) <= 20):
        raise AppError("That is not a valid phone number.", code="invalid_phone")
    return cleaned


def today(tenant: Tenant) -> dt.date:
    return dt.datetime.now(ZoneInfo(tenant.timezone)).date()


def _in_scope(query: Select, scope: Scope) -> Select:
    return query if scope is None else query.where(Member.home_branch_id.in_(scope))


def get_member(
    session: Session,
    tenant_id: uuid.UUID,
    member_id: uuid.UUID,
    scope: Scope,
    *,
    lock: bool = False,
) -> Member:
    query = select(Member).where(Member.tenant_id == tenant_id, Member.id == member_id)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    member = session.scalars(_in_scope(query, scope)).one_or_none()
    if member is None:
        raise NotFoundError("Member not found.")
    return member


def record(session: Session, member: Member, actor: Actor, event: str, **details) -> None:
    session.add(
        MemberEvent(
            tenant_id=member.tenant_id,
            member_id=member.id,
            event=event,
            occurred_at=now(),
            actor_user_id=actor.user_id,
            actor_name=actor.name,
            **details,
        )
    )


# --- duplicates --------------------------------------------------------------------------


def _describe(session: Session, member: Member, scope: Scope) -> str:
    """Names the other record only if the actor is allowed to see it."""
    if scope is not None and member.home_branch_id not in scope:
        return "a member of another branch"
    archived = " (archived - restore it instead)" if member.status == "archived" else ""
    return f"{member.code} {member.full_name}{archived}"


def _reject_duplicates(
    session: Session, tenant_id: uuid.UUID, values: dict, scope: Scope, own_id=None
) -> None:
    for field, label in (("phone", "phone number"), ("email", "email address")):
        value = values.get(field)
        if not value:
            continue
        query = select(Member).where(Member.tenant_id == tenant_id, getattr(Member, field) == value)
        if own_id:
            query = query.where(Member.id != own_id)
        other = session.scalars(query).one_or_none()
        if other:
            message = f"This {label} already belongs to {_describe(session, other, scope)}."
            raise ConflictError(
                message, [{"field": field, "message": message}], code="duplicate_member"
            )


def _warn_possible_duplicate(
    session: Session, tenant_id: uuid.UUID, values: dict, scope: Scope
) -> None:
    if not values.get("date_of_birth"):
        return
    matches = session.scalars(
        select(Member)
        .where(
            Member.tenant_id == tenant_id,
            Member.date_of_birth == values["date_of_birth"],
            func.lower(Member.full_name) == values["full_name"].lower(),
        )
        .limit(5)
    ).all()
    if matches:
        details = [
            {
                "field": "full_name",
                "message": f"Same name and date of birth as {_describe(session, m, scope)}.",
            }
            for m in matches
        ]
        raise ConflictError("This may be an existing member.", details, code="possible_duplicate")


# --- registration and profile ------------------------------------------------------------


def _require_open_branch(
    session: Session, tenant_id: uuid.UUID, branch_id: uuid.UUID, scope: Scope
) -> None:
    if scope is not None and branch_id not in scope:
        raise NotFoundError("Branch not found.")
    branch = tenants.get_branch(session, tenant_id, branch_id)
    if branch.status != BranchStatus.ACTIVE:
        raise ConflictError("That branch is inactive.", code="branch_inactive")


def _clean(tenant: Tenant, values: dict) -> dict:
    values = dict(values)
    if values.get("phone"):
        values["phone"] = normalize_phone(values["phone"], tenant.country_code)
    if values.get("email"):
        values["email"] = values["email"].lower()
    born = values.get("date_of_birth")
    if born and not dt.date(1900, 1, 1) <= born <= today(tenant):
        raise AppError("The date of birth is not plausible.", code="invalid_date_of_birth")
    return values


def register(
    session: Session,
    tenant_id: uuid.UUID,
    actor: Actor,
    values: dict,
    scope: Scope,
    *,
    confirm_possible_duplicate: bool = False,
) -> Member:
    tenant = tenants.get_tenant(session, tenant_id, lock=True)
    values = _clean(tenant, values)
    _require_open_branch(session, tenant_id, values["home_branch_id"], scope)
    _reject_duplicates(session, tenant_id, values, scope)
    if not confirm_possible_duplicate:
        _warn_possible_duplicate(session, tenant_id, values, scope)

    last = session.scalar(
        select(func.max(Member.member_number)).where(Member.tenant_id == tenant_id)
    )
    values["joined_on"] = values.get("joined_on") or today(tenant)
    member = Member(tenant_id=tenant_id, member_number=(last or 0) + 1, **values)
    session.add(member)
    session.flush()
    record(session, member, actor, "registered", to_status=member.status)
    session.commit()
    return member


def update_member(
    session: Session,
    tenant_id: uuid.UUID,
    member_id: uuid.UUID,
    actor: Actor,
    changes: dict,
    scope: Scope,
) -> Member:
    tenant = tenants.get_tenant(session, tenant_id, lock=True)
    member = get_member(session, tenant_id, member_id, scope, lock=True)
    if member.status == MemberStatus.ARCHIVED:
        raise ConflictError("Restore the member before editing.", code="member_archived")
    changes = _clean(tenant, changes)
    changed = {name: new for name, new in changes.items() if getattr(member, name) != new}
    if "home_branch_id" in changed:
        _require_open_branch(session, tenant_id, changed["home_branch_id"], scope)
    _reject_duplicates(session, tenant_id, changed, scope, own_id=member.id)
    if changed:
        for name, new in changed.items():
            setattr(member, name, new)
        record(session, member, actor, "updated", changed_fields=sorted(changed))
    session.commit()
    return member


def change_status(
    session: Session,
    tenant_id: uuid.UUID,
    member_id: uuid.UUID,
    actor: Actor,
    target: MemberStatus,
    reason: str | None,
    scope: Scope,
    *,
    may_restrict: bool,
) -> Member:
    tenant = tenants.get_tenant(session, tenant_id, lock=True)
    member = get_member(session, tenant_id, member_id, scope, lock=True)
    current = MemberStatus(member.status)
    if target not in TRANSITIONS[current]:
        raise ConflictError(
            f"A member who is {current} cannot become {target}.", code="invalid_transition"
        )
    if RESTRICTED_STATUSES & {current, target} and not may_restrict:
        raise ForbiddenError("Only an owner or admin can suspend or archive members.")
    if target == MemberStatus.SUSPENDED and not reason:
        raise AppError("Give a reason for the suspension.", code="reason_required")
    if target == MemberStatus.ARCHIVED and _has_open_subscription(session, member, tenant):
        raise ConflictError("Cancel the membership first.", code="membership_open")
    member.status = target
    record(
        session,
        member,
        actor,
        "status_changed",
        from_status=current,
        to_status=target,
        reason=reason,
    )
    session.commit()
    return member


def _has_open_subscription(session: Session, member: Member, tenant: Tenant) -> bool:
    """A running or queued membership."""
    query = select(Subscription.id).where(
        Subscription.tenant_id == member.tenant_id,
        Subscription.member_id == member.id,
        Subscription.ended_as.is_(None),
        Subscription.end_date >= today(tenant),
    )
    return session.scalar(query.limit(1)) is not None


# --- search and history ------------------------------------------------------------------

SORT_COLUMNS = {
    "name": Member.full_name,
    "number": Member.member_number,
    "joined": Member.joined_on,
}


def count_by_branch(
    session: Session, tenant: Tenant, scope: Scope, branch_id: uuid.UUID | None = None
) -> list[tuple[uuid.UUID, str, int]]:
    """(home branch, status, members), archived members left out, within the caller's scope."""
    statement = select(Member.home_branch_id, Member.status, func.count()).where(
        Member.tenant_id == tenant.id, Member.status != MemberStatus.ARCHIVED
    )
    statement = _in_scope(statement, scope)
    if branch_id:
        statement = statement.where(Member.home_branch_id == branch_id)
    rows = session.execute(statement.group_by(Member.home_branch_id, Member.status))
    return [(branch, str(status), int(count)) for branch, status, count in rows]


def search(
    session: Session,
    tenant: Tenant,
    scope: Scope,
    *,
    query: str | None,
    status: MemberStatus | None,
    branch_id: uuid.UUID | None,
    sort: str,
    descending: bool,
    page: int,
    page_size: int,
) -> tuple[list[Member], int]:
    """Archived members appear only when asked for by status."""
    statement = select(Member).where(Member.tenant_id == tenant.id)
    statement = _in_scope(statement, scope)
    if status:
        statement = statement.where(Member.status == status)
    else:
        statement = statement.where(Member.status != MemberStatus.ARCHIVED)
    if branch_id:
        statement = statement.where(Member.home_branch_id == branch_id)
    if query and (term := query.strip()):
        matches = [
            Member.full_name.icontains(term, autoescape=True),
            Member.email.icontains(term, autoescape=True),
        ]
        digits = "".join(c for c in term if c.isdigit())
        number = term[1:] if term[:1] in "Mm" else term
        if number.isdigit() and len(number) <= 9:
            matches.append(Member.member_number == int(number))
        # Only treat it as a phone number if it looks like one.
        # A leading trunk zero is not part of the stored international form.
        national = digits.lstrip("0")
        if national and len(digits) >= 4 and not set(term) - set("0123456789+ ()-"):
            matches.append(Member.phone.contains(national))
        statement = statement.where(or_(*matches))

    total = session.scalar(select(func.count()).select_from(statement.subquery()))
    column = SORT_COLUMNS[sort]
    order = column.desc() if descending else column.asc()
    items = session.scalars(
        statement.order_by(order, Member.member_number)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return list(items), total


def history(
    session: Session, member: Member, page: int, page_size: int
) -> tuple[list[MemberEvent], int]:
    """Includes membership changes. Visits are listed separately, by the attendance module."""
    where = (MemberEvent.tenant_id == member.tenant_id, MemberEvent.member_id == member.id)
    total = session.scalar(select(func.count()).select_from(MemberEvent).where(*where))
    items = session.scalars(
        select(MemberEvent)
        .where(*where)
        .order_by(MemberEvent.occurred_at.desc(), MemberEvent.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return list(items), total


# --- photo and documents -----------------------------------------------------------------


def _lock_editable(session: Session, member: Member) -> None:
    """Locks the gym, then re-reads the member so that a concurrent archive is seen."""
    tenants.get_tenant(session, member.tenant_id, lock=True)
    session.refresh(member)
    if member.status == MemberStatus.ARCHIVED:
        raise ConflictError("Restore the member before editing.", code="member_archived")


def save_photo(session: Session, member: Member, actor: Actor, data: bytes) -> None:
    content_type = uploads.require_type(
        data, uploads.IMAGE_TYPES, "The photo must be PNG, JPEG or WebP.", "unsupported_image"
    )
    _lock_editable(session, member)
    photo = session.get(MemberPhoto, member.id) or MemberPhoto(
        member_id=member.id, tenant_id=member.tenant_id
    )
    photo.content_type, photo.data = content_type, data
    session.add(photo)
    record(session, member, actor, "photo_updated")
    session.commit()


def get_photo(session: Session, member: Member) -> MemberPhoto:
    photo = session.get(MemberPhoto, member.id)
    if photo is None:
        raise NotFoundError("This member has no photo.")
    return photo


def delete_photo(session: Session, member: Member, actor: Actor) -> None:
    _lock_editable(session, member)
    photo = session.get(MemberPhoto, member.id)
    if photo:
        session.delete(photo)
        record(session, member, actor, "photo_removed")
        session.commit()


def list_documents(session: Session, member: Member) -> list[MemberDocument]:
    return list(
        session.scalars(
            select(MemberDocument)
            .where(
                MemberDocument.tenant_id == member.tenant_id,
                MemberDocument.member_id == member.id,
            )
            .order_by(MemberDocument.created_at, MemberDocument.name)
        )
    )


def get_document(session: Session, member: Member, document_id: uuid.UUID) -> MemberDocument:
    document = session.scalars(
        select(MemberDocument).where(
            MemberDocument.tenant_id == member.tenant_id,
            MemberDocument.member_id == member.id,
            MemberDocument.id == document_id,
        )
    ).one_or_none()
    if document is None:
        raise NotFoundError("Document not found.")
    return document


def add_document(
    session: Session,
    member: Member,
    actor: Actor,
    document_type_id: uuid.UUID,
    name: str,
    data: bytes,
) -> MemberDocument:
    content_type = uploads.require_type(
        data,
        uploads.DOCUMENT_TYPES,
        "Documents must be PDF, PNG, JPEG or WebP.",
        "unsupported_document",
    )
    _lock_editable(session, member)
    kind = session.scalars(
        select(LookupValue).where(
            LookupValue.tenant_id == member.tenant_id,
            LookupValue.id == document_type_id,
            LookupValue.category == LookupCategory.DOCUMENT_TYPE,
            LookupValue.is_active,
        )
    ).one_or_none()
    if kind is None:
        raise NotFoundError("Document type not found.")
    if len(list_documents(session, member)) >= MAX_DOCUMENTS:
        raise ConflictError(f"A member can have {MAX_DOCUMENTS} documents.", code="limit_reached")
    document = MemberDocument(
        tenant_id=member.tenant_id,
        member_id=member.id,
        document_type_id=kind.id,
        name=name,
        content_type=content_type,
        size_bytes=len(data),
        data=data,
    )
    session.add(document)
    record(session, member, actor, "document_added")
    session.commit()
    return document


def delete_document(session: Session, member: Member, actor: Actor, document_id: uuid.UUID) -> None:
    _lock_editable(session, member)
    session.delete(get_document(session, member, document_id))
    record(session, member, actor, "document_removed")
    session.commit()
