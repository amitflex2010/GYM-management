"""Staff, their weekly hours, trainers for members, and a trainer's own view."""

import uuid
from typing import Annotated

from fastapi import APIRouter

from app.api.deps import DbSession, PageNumber, PageSize, require_in_any_branch
from app.api.v1.config_schemas import format_time
from app.api.v1.schemas import RoleOut
from app.api.v1.staff_schemas import (
    AiAccessIn,
    AssignIn,
    AssignmentOut,
    MemberTrainerOut,
    MyMemberDetailOut,
    MyMemberOut,
    MyVisitOut,
    ShiftOut,
    ShiftsIn,
    StaffDetailOut,
    StaffOut,
    StaffProfileIn,
    TrainerOut,
    UnassignIn,
)
from app.core.errors import ForbiddenError, NotFoundError
from app.core.responses import DataResponse, PageMeta, PageResponse
from app.modules.access import service as access
from app.modules.access.models import TenantMembership
from app.modules.access.permissions import Permission, Role
from app.modules.agents import service as agents
from app.modules.attendance import service as attendance
from app.modules.configuration import service as configuration
from app.modules.configuration.models import LookupCategory
from app.modules.members import service as members
from app.modules.members.models import Member
from app.modules.staff import service as staff
from app.modules.staff.models import Shift, TrainerAssignment
from app.modules.tenants import service as tenants

router = APIRouter(prefix="/tenants/{tenant_id}", tags=["staff"])

AnyStaff = Annotated[access.TenantContext, require_in_any_branch(Permission.TENANT_READ)]
Read = Annotated[access.TenantContext, require_in_any_branch(Permission.STAFF_READ)]
Manage = Annotated[access.TenantContext, require_in_any_branch(Permission.STAFF_MANAGE)]
ReadMembers = Annotated[access.TenantContext, require_in_any_branch(Permission.MEMBER_READ)]
Assign = Annotated[access.TenantContext, require_in_any_branch(Permission.TRAINER_ASSIGN)]
Trainer = Annotated[access.TenantContext, require_in_any_branch(Permission.ASSIGNED_MEMBERS_READ)]


def _labels(db: DbSession, tenant_id: uuid.UUID) -> dict[uuid.UUID, str]:
    values = configuration.list_lookups(
        db, tenant_id, LookupCategory.TRAINER_SPECIALIZATION, include_inactive=True
    )
    return {v.id: v.label for v in values}


def _summaries(
    db: DbSession, context: access.TenantContext, people: list[TenantMembership]
) -> list[dict]:
    ids = [p.id for p in people]
    found, counts = staff.profiles(db, ids), staff.trainee_counts(db, ids)
    labels = _labels(db, context.tenant.id)
    result = []
    for person in people:
        profile = found.get(person.id)
        result.append(
            {
                "id": person.id,
                "full_name": person.full_name,
                "status": person.status,
                "roles": [RoleOut.model_validate(a) for a in person.assignments],
                "job_title": profile.job_title if profile else None,
                "engagement_status": staff.engagement_status(profile),
                "bio": profile.bio if profile else None,
                "skills": profile.skills if profile else [],
                "specializations": [
                    labels[i] for i in (profile.specialization_ids if profile else [])
                ],
                "members": counts.get(person.id, 0),
                "manageable": staff.may_manage(context, person),
            }
        )
    return result


def _shifts_out(
    db: DbSession,
    tenant_id: uuid.UUID,
    shifts: list[Shift],
    people: dict[uuid.UUID, TenantMembership],
) -> list[ShiftOut]:
    warnings = staff.conflicts(db, tenant_id, shifts, people)
    branches = {b.id: b.name for b in tenants.list_branches(db, tenant_id, None)}
    return [
        ShiftOut(
            staff_id=s.membership_id,
            full_name=people[s.membership_id].full_name,
            branch_id=s.branch_id,
            branch_name=branches[s.branch_id],
            weekday=s.weekday,
            starts=format_time(s.starts_minute),
            ends=format_time(s.ends_minute),
            warnings=warnings[s.id],
        )
        for s in shifts
    ]


def _detail(
    db: DbSession, context: access.TenantContext, person: TenantMembership
) -> DataResponse[StaffDetailOut]:
    profile = staff.profiles(db, [person.id]).get(person.id)
    private = ("phone", "engagement", "started_on", "ended_on", "notes")
    values = {name: getattr(profile, name) if profile else None for name in private}
    shifts = staff.shifts_of(db, person.id)
    return DataResponse(
        data=StaffDetailOut(
            **_summaries(db, context, [person])[0],
            **values,
            specialization_ids=profile.specialization_ids if profile else [],
            ai_access=agents.has_ai_access(person),
            shifts=_shifts_out(db, context.tenant.id, shifts, {person.id: person}),
        )
    )


# --- staff -------------------------------------------------------------------------------


@router.get("/staff", response_model=PageResponse[StaffOut])
def list_staff(
    context: Read,
    db: DbSession,
    role: Role | None = None,
    page: PageNumber = 1,
    page_size: PageSize = 20,
):
    scope = context.branch_scope(Permission.STAFF_READ)
    people, total = staff.list_staff(
        db, context.tenant.id, scope, role=role, page=page, page_size=page_size
    )
    return PageResponse(
        data=[StaffOut(**values) for values in _summaries(db, context, people)],
        meta=PageMeta(page=page, page_size=page_size, total=total),
    )


@router.get("/staff/{user_id}", response_model=DataResponse[StaffDetailOut])
def get_staff(user_id: uuid.UUID, context: Manage, db: DbSession):
    scope = context.branch_scope(Permission.STAFF_MANAGE)
    person = staff.get_staff(db, context.tenant.id, user_id, scope)
    if not staff.may_manage(context, person):
        raise ForbiddenError("You cannot manage this staff member.")
    return _detail(db, context, person)


@router.put("/staff/{user_id}", response_model=DataResponse[StaffDetailOut])
def save_staff(user_id: uuid.UUID, body: StaffProfileIn, context: Manage, db: DbSession):
    person = staff.save_profile(db, context, user_id, body.model_dump())
    return _detail(db, context, person)


@router.put("/staff/{user_id}/ai-access", response_model=DataResponse[StaffDetailOut])
def set_ai_access(user_id: uuid.UUID, body: AiAccessIn, context: Manage, db: DbSession):
    """Owners only: whether this person may use AI access at all."""
    person = agents.set_ai_access(db, context, user_id, body.enabled)
    return _detail(db, context, person)


@router.put("/staff/{user_id}/shifts", response_model=DataResponse[StaffDetailOut])
def save_shifts(user_id: uuid.UUID, body: ShiftsIn, context: Manage, db: DbSession):
    periods = [staff.Period(s.weekday, s.starts, s.ends, s.branch_id) for s in body.shifts]
    person = staff.replace_shifts(db, context, user_id, periods)
    return _detail(db, context, person)


@router.get("/branches/{branch_id}/schedule", response_model=DataResponse[list[ShiftOut]])
def get_schedule(branch_id: uuid.UUID, context: Read, db: DbSession):
    scope = context.branch_scope(Permission.STAFF_READ)
    if scope is not None and branch_id not in scope:
        raise NotFoundError("Branch not found.")
    tenants.get_branch(db, context.tenant.id, branch_id)
    shifts, people = staff.rota(db, context.tenant.id, branch_id)
    return DataResponse(data=_shifts_out(db, context.tenant.id, shifts, people))


@router.get("/my/shifts", response_model=DataResponse[list[ShiftOut]])
def my_shifts(context: AnyStaff, db: DbSession):
    mine = staff.shifts_of(db, context.membership.id)
    people = {context.membership.id: context.membership}
    return DataResponse(data=_shifts_out(db, context.tenant.id, mine, people))


# --- a member's trainer ------------------------------------------------------------------


def _member(db, context: access.TenantContext, member_id: uuid.UUID, permission) -> Member:
    """404 if the person may not see the member; 403 if they see it but may not do this."""
    scope = context.branch_scope(Permission.MEMBER_READ)
    member = members.get_member(db, context.tenant.id, member_id, scope)
    if not context.has(permission, member.home_branch_id):
        raise ForbiddenError("You do not have permission to do this.")
    return member


def _actor(context: access.TenantContext) -> members.Actor:
    return members.Actor(context.user.id, context.membership.full_name)


def _trainer_view(db: DbSession, member: Member) -> DataResponse[MemberTrainerOut]:
    rows: list[TrainerAssignment] = staff.assignments(db, member)
    people = {a.trainer_id: db.get_one(TenantMembership, a.trainer_id) for a in rows}
    profiles = staff.profiles(db, people)

    def out(assignment: TrainerAssignment) -> AssignmentOut:
        values = {
            name: getattr(assignment, name)
            for name in AssignmentOut.model_fields
            if name != "trainer_name"
        }
        return AssignmentOut(**values, trainer_name=people[assignment.trainer_id].full_name)

    current = next((a for a in rows if a.ended_at is None), None)
    available = bool(current) and staff.can_train(
        people[current.trainer_id], profiles.get(current.trainer_id), member.home_branch_id
    )
    return DataResponse(
        data=MemberTrainerOut(
            current=out(current) if current else None,
            current_available=available,
            history=[out(a) for a in rows if a.ended_at is not None],
        )
    )


@router.get("/branches/{branch_id}/trainers", response_model=DataResponse[list[TrainerOut]])
def list_trainers(branch_id: uuid.UUID, context: Assign, db: DbSession):
    if not context.has(Permission.TRAINER_ASSIGN, branch_id):
        raise NotFoundError("Branch not found.")
    tenants.get_branch(db, context.tenant.id, branch_id)
    people = staff.available_trainers(db, context.tenant.id, branch_id)
    return DataResponse(
        data=[
            TrainerOut(**{k: v[k] for k in TrainerOut.model_fields})
            for v in _summaries(db, context, people)
        ]
    )


@router.get("/members/{member_id}/trainer", response_model=DataResponse[MemberTrainerOut])
def get_member_trainer(member_id: uuid.UUID, context: ReadMembers, db: DbSession):
    return _trainer_view(db, _member(db, context, member_id, Permission.MEMBER_READ))


@router.put("/members/{member_id}/trainer", response_model=DataResponse[MemberTrainerOut])
def assign_trainer(member_id: uuid.UUID, body: AssignIn, context: Assign, db: DbSession):
    member = _member(db, context, member_id, Permission.TRAINER_ASSIGN)
    staff.assign(db, member, _actor(context), body.trainer_id, body.reason)
    return _trainer_view(db, member)


@router.post("/members/{member_id}/trainer/end", response_model=DataResponse[MemberTrainerOut])
def end_trainer(member_id: uuid.UUID, body: UnassignIn, context: Assign, db: DbSession):
    member = _member(db, context, member_id, Permission.TRAINER_ASSIGN)
    staff.unassign(db, member, _actor(context), body.reason)
    return _trainer_view(db, member)


# --- a trainer's own members -------------------------------------------------------------


def _mine(member: Member) -> dict:
    return {
        "id": member.id,
        "member_code": member.code,
        "full_name": member.full_name,
        "phone": member.phone,
        "status": member.status,
    }


@router.get("/my/members", response_model=DataResponse[list[MyMemberOut]])
def my_members(context: Trainer, db: DbSession):
    return DataResponse(data=[MyMemberOut(**_mine(m)) for m in staff.my_members(db, context)])


@router.get("/my/members/{member_id}", response_model=DataResponse[MyMemberDetailOut])
def my_member(member_id: uuid.UUID, context: Trainer, db: DbSession):
    member = staff.my_member(db, context, member_id)
    tenant = context.tenant
    branches = {b.id: b for b in tenants.list_branches(db, tenant.id, None)}
    home = branches[member.home_branch_id]
    check = attendance.eligibility(db, tenant, member, home)
    # Being closed right now says nothing about the membership.
    may_train = check.allowed or check.code == "outside_hours"
    rows, _ = attendance.history(db, tenant.id, None, member_id=member.id, page=1, page_size=20)
    visits = []
    for visit in rows:
        if visit.cancelled_at:
            continue
        branch = branches[visit.branch_id]
        arrived = visit.checked_in_at.astimezone(attendance.zone(tenant, branch))
        visits.append(
            MyVisitOut(
                visit_date=visit.visit_date, in_time=f"{arrived:%H:%M}", branch_name=branch.name
            )
        )
    return DataResponse(
        data=MyMemberDetailOut(
            **_mine(member),
            emergency_contact_name=member.emergency_contact_name,
            emergency_contact_phone=member.emergency_contact_phone,
            may_train=may_train,
            membership="Active membership." if check.code == "outside_hours" else check.reason,
            visits=visits,
        )
    )
