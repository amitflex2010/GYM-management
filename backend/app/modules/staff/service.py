"""Staff profiles, weekly hours, scheduling conflicts and trainer assignments.

Writes lock the gym row first, like changes to roles, so a role cannot be removed while the same
person is being assigned.
"""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, selectinload

from app.core.errors import AppError, ConflictError, ForbiddenError, NotFoundError
from app.modules.access.models import MembershipStatus, RoleAssignment, TenantMembership
from app.modules.access.permissions import OWNER_MANAGED_ROLES, Permission, Role
from app.modules.access.service import TenantContext
from app.modules.configuration import service as configuration
from app.modules.configuration.models import LookupCategory
from app.modules.identity.service import now
from app.modules.members import service as members
from app.modules.members.models import Member, MemberStatus
from app.modules.staff.models import (
    EngagementStatus,
    Shift,
    StaffProfile,
    TrainerAssignment,
)
from app.modules.tenants import service as tenants
from app.modules.tenants.models import Tenant


@dataclass(frozen=True, order=True)
class Period:
    weekday: int
    starts_minute: int
    ends_minute: int
    branch_id: uuid.UUID


# --- who is staff ------------------------------------------------------------------------


def _staff_query(tenant_id: uuid.UUID, scope: set[uuid.UUID] | None):
    """Gym users with a staff role; a branch-limited viewer sees those who work there."""
    role = select(RoleAssignment.id).where(
        RoleAssignment.membership_id == TenantMembership.id, RoleAssignment.role != Role.MEMBER
    )
    if scope is not None:
        role = role.where(RoleAssignment.branch_id.is_(None) | RoleAssignment.branch_id.in_(scope))
    return (
        select(TenantMembership)
        .where(TenantMembership.tenant_id == tenant_id, role.exists())
        .options(selectinload(TenantMembership.assignments))
        .execution_options(populate_existing=True)
    )


def list_staff(
    session: Session,
    tenant_id: uuid.UUID,
    scope: set[uuid.UUID] | None,
    *,
    role: Role | None = None,
    page: int,
    page_size: int,
) -> tuple[list[TenantMembership], int]:
    query = _staff_query(tenant_id, scope)
    if role:
        query = query.where(TenantMembership.assignments.any(RoleAssignment.role == role))
    total = session.scalar(select(func.count()).select_from(query.subquery()))
    items = session.scalars(
        query.order_by(TenantMembership.full_name, TenantMembership.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(items), total


def get_staff(
    session: Session,
    tenant_id: uuid.UUID,
    membership_id: uuid.UUID,
    scope: set[uuid.UUID] | None,
) -> TenantMembership:
    found = session.scalars(
        _staff_query(tenant_id, scope).where(TenantMembership.id == membership_id)
    ).one_or_none()
    if found is None:
        raise NotFoundError("Staff member not found.")
    return found


def may_manage(context: TenantContext, person: TenantMembership) -> bool:
    """Only owners manage owners and admins; a branch admin only people wholly in their branches."""
    if context.is_owner:
        return True
    if not context.has_anywhere(Permission.STAFF_MANAGE):
        return False
    if OWNER_MANAGED_ROLES.intersection(a.role for a in person.assignments):
        return False
    scope = context.branch_scope(Permission.STAFF_MANAGE)
    return scope is None or all(a.branch_id in scope for a in person.assignments)


def _locked_staff(
    session: Session, context: TenantContext, membership_id: uuid.UUID
) -> tuple[Tenant, TenantMembership]:
    tenant = tenants.get_tenant(session, context.tenant.id, lock=True)
    scope = context.branch_scope(Permission.STAFF_MANAGE)
    person = get_staff(session, tenant.id, membership_id, scope)
    if not may_manage(context, person):
        raise ForbiddenError("You cannot manage this staff member.")
    return tenant, person


def profiles(session: Session, ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, StaffProfile]:
    rows = session.scalars(select(StaffProfile).where(StaffProfile.membership_id.in_(list(ids))))
    return {p.membership_id: p for p in rows}


def _profile(session: Session, person: TenantMembership) -> StaffProfile | None:
    return profiles(session, [person.id]).get(person.id)


def engagement_status(profile: StaffProfile | None) -> str:
    return profile.engagement_status if profile else EngagementStatus.ACTIVE


# --- profiles ----------------------------------------------------------------------------


def save_profile(
    session: Session, context: TenantContext, membership_id: uuid.UUID, values: dict
) -> TenantMembership:
    tenant, person = _locked_staff(session, context, membership_id)
    profile = _profile(session, person)
    held = set(profile.specialization_ids) if profile else set()

    wanted = list(dict.fromkeys(values["specialization_ids"]))
    active = {
        v.id
        for v in configuration.list_lookups(
            session, tenant.id, LookupCategory.TRAINER_SPECIALIZATION, include_inactive=False
        )
    }
    if set(wanted) - active - held:
        raise AppError("Unknown specialization.", code="unknown_specialization")

    ended = values["engagement_status"] == EngagementStatus.ENDED
    if ended and not values["ended_on"]:
        values["ended_on"] = members.today(tenant)
    if not ended:
        values["ended_on"] = None
    if values["ended_on"] and values["started_on"] and values["ended_on"] < values["started_on"]:
        raise AppError("The end date is before the start date.", code="invalid_dates")

    if profile is None:
        profile = StaffProfile(tenant_id=tenant.id, membership_id=person.id)
        session.add(profile)
    for name, value in (values | {"specialization_ids": wanted}).items():
        setattr(profile, name, value)

    if ended:
        session.execute(delete(Shift).where(Shift.membership_id == person.id))
        _end_all(session, person, context, "The trainer's engagement ended.")
    session.commit()
    return person


# --- weekly hours ------------------------------------------------------------------------


def shifts_of(session: Session, membership_id: uuid.UUID) -> list[Shift]:
    return list(
        session.scalars(
            select(Shift)
            .where(Shift.membership_id == membership_id)
            .order_by(Shift.weekday, Shift.starts_minute)
        )
    )


def _has_role_at(person: TenantMembership, branch_id: uuid.UUID, role: Role | None = None) -> bool:
    return any(
        a.role != Role.MEMBER
        and (role is None or a.role == role)
        and a.branch_id in (None, branch_id)
        for a in person.assignments
    )


def replace_shifts(
    session: Session, context: TenantContext, membership_id: uuid.UUID, periods: list[Period]
) -> TenantMembership:
    """The whole week at once. Overlaps are refused; other conflicts are only reported."""
    tenant, person = _locked_staff(session, context, membership_id)
    if periods and engagement_status(_profile(session, person)) == EngagementStatus.ENDED:
        raise ConflictError("Their engagement has ended.", code="engagement_ended")
    held = {s.branch_id for s in shifts_of(session, person.id)}
    for branch_id in {p.branch_id for p in periods}:
        branch = tenants.get_branch(session, tenant.id, branch_id)
        if branch.status != "active" and branch_id not in held:
            raise ConflictError("That branch is inactive.", code="branch_inactive")
        if not _has_role_at(person, branch_id):
            raise ConflictError(
                f"They have no staff role at {branch.name}.", code="no_role_at_branch"
            )
    ordered = sorted(periods)
    for before, after in zip(ordered, ordered[1:], strict=False):
        if before.weekday == after.weekday and after.starts_minute < before.ends_minute:
            raise ConflictError(
                "Two shifts of one person cannot overlap, even at different branches.",
                code="shift_overlap",
            )
    session.execute(delete(Shift).where(Shift.membership_id == person.id))
    session.add_all(
        Shift(
            tenant_id=tenant.id,
            membership_id=person.id,
            branch_id=p.branch_id,
            weekday=p.weekday,
            starts_minute=p.starts_minute,
            ends_minute=p.ends_minute,
        )
        for p in periods
    )
    session.commit()
    return person


def _within(intervals: list[tuple[int, int]], starts: int, ends: int) -> bool:
    """Whether the opening intervals, joined where they touch, cover the whole shift."""
    reached = starts
    for opens, closes in sorted(intervals):
        if opens <= reached < closes:
            reached = closes
    return reached >= ends


def conflicts(
    session: Session,
    tenant_id: uuid.UUID,
    shifts: list[Shift],
    people: dict[uuid.UUID, TenantMembership],
) -> dict[uuid.UUID, list[str]]:
    """Warnings per shift: things that changed around it, or are unusual but allowed."""
    branches = {b.id: b for b in tenants.list_branches(session, tenant_id, None)}
    schedules: dict[uuid.UUID | None, list] = {}
    found = profiles(session, people)
    result = {}
    for shift in shifts:
        person, branch = people[shift.membership_id], branches[shift.branch_id]
        warnings = []
        if person.status != MembershipStatus.ACTIVE:
            warnings.append(f"account {person.status}")
        if engagement_status(found.get(person.id)) == EngagementStatus.ON_LEAVE:
            warnings.append("on leave")
        if not _has_role_at(person, branch.id):
            warnings.append("no staff role at this branch any more")
        if branch.status != "active":
            warnings.append("branch is inactive")
        key = branch.id if branch.has_own_hours else None
        if key not in schedules:
            schedules[key] = configuration.get_schedule(session, tenant_id, key)
        # A gym that has not entered opening hours is not held to them.
        if schedules[key] or branch.has_own_hours:
            day = [
                (i.opens_minute, i.closes_minute)
                for i in schedules[key]
                if i.weekday == shift.weekday
            ]
            if not _within(day, shift.starts_minute, shift.ends_minute):
                warnings.append("outside opening hours")
        result[shift.id] = warnings
    return result


def rota(
    session: Session,
    tenant_id: uuid.UUID,
    branch_id: uuid.UUID,
) -> tuple[list[Shift], dict[uuid.UUID, TenantMembership]]:
    shifts = list(
        session.scalars(
            select(Shift)
            .where(Shift.tenant_id == tenant_id, Shift.branch_id == branch_id)
            .order_by(Shift.weekday, Shift.starts_minute, Shift.id)
        )
    )
    people = session.scalars(
        select(TenantMembership)
        .where(TenantMembership.id.in_({s.membership_id for s in shifts}))
        .options(selectinload(TenantMembership.assignments))
    )
    return shifts, {p.id: p for p in people}


# --- trainer assignments -----------------------------------------------------------------


def can_train(person: TenantMembership, profile: StaffProfile | None, branch_id: uuid.UUID) -> bool:
    return (
        person.status == MembershipStatus.ACTIVE
        and _has_role_at(person, branch_id, Role.TRAINER)
        and engagement_status(profile) == EngagementStatus.ACTIVE
    )


def available_trainers(
    session: Session, tenant_id: uuid.UUID, branch_id: uuid.UUID
) -> list[TenantMembership]:
    people = session.scalars(
        _staff_query(tenant_id, {branch_id}).order_by(TenantMembership.full_name)
    ).all()
    found = profiles(session, [p.id for p in people])
    return [p for p in people if can_train(p, found.get(p.id), branch_id)]


def trainee_counts(session: Session, ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, int]:
    rows = session.execute(
        select(TrainerAssignment.trainer_id, func.count())
        .where(TrainerAssignment.trainer_id.in_(list(ids)), TrainerAssignment.ended_at.is_(None))
        .group_by(TrainerAssignment.trainer_id)
    )
    return dict(rows.all())


def assignments(session: Session, member: Member) -> list[TrainerAssignment]:
    """Current first, then the most recently ended."""
    return list(
        session.scalars(
            select(TrainerAssignment)
            .where(
                TrainerAssignment.tenant_id == member.tenant_id,
                TrainerAssignment.member_id == member.id,
            )
            .order_by(TrainerAssignment.ended_at.desc().nulls_first())
            .execution_options(populate_existing=True)
        )
    )


def _end(
    session: Session,
    member: Member,
    assignment: TrainerAssignment,
    actor: members.Actor,
    reason: str,
) -> None:
    assignment.ended_at = now()
    assignment.ended_by_name = actor.name
    assignment.end_reason = reason
    trainer = session.get_one(TenantMembership, assignment.trainer_id)
    members.record(
        session, member, actor, "trainer_unassigned", detail=trainer.full_name, reason=reason
    )


def _end_all(
    session: Session, trainer: TenantMembership, context: TenantContext, reason: str
) -> None:
    actor = members.Actor(context.user.id, context.membership.full_name)
    for assignment in session.scalars(
        select(TrainerAssignment).where(
            TrainerAssignment.trainer_id == trainer.id, TrainerAssignment.ended_at.is_(None)
        )
    ):
        member = session.get_one(Member, assignment.member_id)
        _end(session, member, assignment, actor, reason)


def _current(session: Session, member: Member) -> TrainerAssignment | None:
    return next((a for a in assignments(session, member) if a.ended_at is None), None)


def assign(
    session: Session,
    member: Member,
    actor: members.Actor,
    trainer_id: uuid.UUID,
    reason: str | None,
) -> None:
    """Assigns, or reassigns, keeping the earlier assignment as history."""
    tenants.get_tenant(session, member.tenant_id, lock=True)
    session.refresh(member)
    if member.status == MemberStatus.ARCHIVED:
        raise ConflictError("Restore the member first.", code="member_archived")
    trainer = get_staff(session, member.tenant_id, trainer_id, None)
    if not can_train(trainer, _profile(session, trainer), member.home_branch_id):
        raise ConflictError(
            "That person is not an active trainer at the member's branch.",
            code="trainer_unavailable",
        )
    current = _current(session, member)
    if current:
        if current.trainer_id == trainer.id:
            raise ConflictError("Already this member's trainer.", code="already_assigned")
        _end(session, member, current, actor, reason or "Reassigned.")
        session.flush()  # the old row must stop being current before the new one is inserted
    session.add(
        TrainerAssignment(
            tenant_id=member.tenant_id,
            member_id=member.id,
            trainer_id=trainer.id,
            started_at=now(),
            assigned_by_name=actor.name,
        )
    )
    members.record(
        session, member, actor, "trainer_assigned", detail=trainer.full_name, reason=reason
    )
    session.commit()


def unassign(session: Session, member: Member, actor: members.Actor, reason: str) -> None:
    tenants.get_tenant(session, member.tenant_id, lock=True)
    current = _current(session, member)
    if current is None:
        raise ConflictError("The member has no trainer.", code="no_trainer")
    _end(session, member, current, actor, reason)
    session.commit()


# --- a trainer's own members -------------------------------------------------------------


def _my_members(context: TenantContext):
    """Members assigned to the signed-in trainer, at branches where they are a trainer."""
    query = (
        select(Member)
        .join(TrainerAssignment, TrainerAssignment.member_id == Member.id)
        .where(
            Member.tenant_id == context.tenant.id,
            Member.status != MemberStatus.ARCHIVED,
            TrainerAssignment.trainer_id == context.membership.id,
            TrainerAssignment.ended_at.is_(None),
        )
    )
    scope = context.branch_scope(Permission.ASSIGNED_MEMBERS_READ)
    return query if scope is None else query.where(Member.home_branch_id.in_(scope))


def my_members(session: Session, context: TenantContext) -> list[Member]:
    return list(session.scalars(_my_members(context).order_by(Member.full_name)))


def my_member(session: Session, context: TenantContext, member_id: uuid.UUID) -> Member:
    member = session.scalars(_my_members(context).where(Member.id == member_id)).one_or_none()
    if member is None:
        raise NotFoundError("Member not found.")
    return member
