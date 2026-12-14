"""Exercises, plans, assignments, workout records and measurements.

Who may reach a member's records: their assigned trainer, and owners and admins at the member's
branch. Every write holds the gym lock.
"""

import datetime as dt
import uuid
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, ConflictError, ForbiddenError, NotFoundError
from app.modules.access.permissions import Permission
from app.modules.access.service import TenantContext
from app.modules.configuration import service as configuration
from app.modules.configuration.models import LookupCategory
from app.modules.identity.service import now
from app.modules.members import service as members
from app.modules.members.models import Member, MemberStatus
from app.modules.staff import service as staff
from app.modules.tenants import service as tenants
from app.modules.workouts.models import (
    Exercise,
    Measurement,
    PlanAssignment,
    PlanVersion,
    WorkoutLog,
    WorkoutPlan,
)

COACH, MANAGE = Permission.WORKOUT_COACH, Permission.WORKOUT_MANAGE
TREND_WEEKS = 12
RECENT = 30


def _lock(session: Session, context: TenantContext) -> None:
    tenants.get_tenant(session, context.tenant.id, lock=True)


def require_library(context: TenantContext) -> None:
    if not (context.has_anywhere(COACH) or context.has_anywhere(MANAGE)):
        raise ForbiddenError("You do not have permission to do this.")


def may_edit(context: TenantContext, item: Exercise | WorkoutPlan) -> bool:
    """Shared by the whole gym: its author, or a gym-wide manager."""
    if context.has(MANAGE):
        return True
    own = item.created_by_id == context.membership.id
    return own and (context.has_anywhere(COACH) or context.has_anywhere(MANAGE))


def reach(session: Session, context: TenantContext, member_id: uuid.UUID) -> Member:
    """The member, if this person may see their workouts and measurements."""
    tenant_id = context.tenant.id
    if context.has_anywhere(COACH):
        try:
            return staff.my_member(session, context, member_id)
        except NotFoundError:
            pass
    if context.has_anywhere(MANAGE):
        return members.get_member(session, tenant_id, member_id, context.branch_scope(MANAGE))
    if context.has_anywhere(Permission.MEMBER_READ):
        scope = context.branch_scope(Permission.MEMBER_READ)
        members.get_member(session, tenant_id, member_id, scope)  # 404 if not visible
        raise ForbiddenError("You do not have permission to do this.")
    if context.has_anywhere(COACH):
        raise NotFoundError("Member not found.")
    raise ForbiddenError("You do not have permission to do this.")


def _save_named(session: Session, item, values: dict, constraint: str, message: str) -> None:
    try:
        with session.begin_nested():
            for name, value in values.items():
                setattr(item, name, value)
            session.add(item)
    except IntegrityError as error:
        if error.orig.diag.constraint_name != constraint:
            raise
        raise ConflictError(message, code="name_taken") from error


# --- the exercise library ----------------------------------------------------------------


def list_exercises(session: Session, tenant_id: uuid.UUID) -> list[Exercise]:
    query = select(Exercise).where(Exercise.tenant_id == tenant_id)
    return list(session.scalars(query.order_by(func.lower(Exercise.name))))


def get_exercise(session: Session, tenant_id: uuid.UUID, exercise_id: uuid.UUID) -> Exercise:
    found = session.scalars(
        select(Exercise).where(Exercise.tenant_id == tenant_id, Exercise.id == exercise_id)
    ).one_or_none()
    if found is None:
        raise NotFoundError("Exercise not found.")
    return found


def save_exercise(
    session: Session, context: TenantContext, exercise_id: uuid.UUID | None, values: dict
) -> Exercise:
    """Creates when `exercise_id` is None."""
    require_library(context)
    _lock(session, context)
    tenant_id = context.tenant.id
    if exercise_id:
        found = get_exercise(session, tenant_id, exercise_id)
        if not may_edit(context, found):
            raise ForbiddenError("Only its author or an owner or admin can change this.")
    else:
        found = Exercise(tenant_id=tenant_id, created_by_id=context.membership.id)
    category = values.get("category_id")
    if category and category != found.category_id:
        active = configuration.list_lookups(
            session, tenant_id, LookupCategory.EXERCISE_CATEGORY, include_inactive=False
        )
        if category not in {v.id for v in active}:
            raise AppError("Unknown exercise category.", code="unknown_category")
    _save_named(
        session,
        found,
        values,
        "uq_exercises_tenant_id_name",
        "An exercise with that name already exists.",
    )
    session.commit()
    return found


# --- plans and their versions ------------------------------------------------------------


def list_plans(session: Session, tenant_id: uuid.UUID) -> list[WorkoutPlan]:
    query = select(WorkoutPlan).where(WorkoutPlan.tenant_id == tenant_id)
    return list(session.scalars(query.order_by(func.lower(WorkoutPlan.name))))


def get_plan(session: Session, tenant_id: uuid.UUID, plan_id: uuid.UUID) -> WorkoutPlan:
    found = session.scalars(
        select(WorkoutPlan).where(WorkoutPlan.tenant_id == tenant_id, WorkoutPlan.id == plan_id)
    ).one_or_none()
    if found is None:
        raise NotFoundError("Workout plan not found.")
    return found


def versions(session: Session, plan: WorkoutPlan) -> list[PlanVersion]:
    """Newest first."""
    query = select(PlanVersion).where(PlanVersion.plan_id == plan.id)
    return list(session.scalars(query.order_by(PlanVersion.number.desc())))


def _days(session: Session, tenant_id: uuid.UUID, days: list[dict], before: list) -> list[dict]:
    """Checks the exercises and keeps their names with the version. A retired exercise may stay
    in a plan that already had it."""
    library = {e.id: e for e in list_exercises(session, tenant_id)}
    kept = {item["exercise_id"] for day in before for item in day["items"]}
    result = []
    for day in days:
        items = []
        for item in day["items"]:
            exercise = library.get(item["exercise_id"])
            key = str(item["exercise_id"])
            if exercise is None or (not exercise.is_active and key not in kept):
                raise AppError("Unknown or retired exercise.", code="unknown_exercise")
            items.append(item | {"exercise_id": key, "name": exercise.name})
        result.append({"name": day["name"], "items": items})
    return result


def save_plan(
    session: Session,
    context: TenantContext,
    plan_id: uuid.UUID | None,
    *,
    name: str,
    goal: str | None,
    days: list[dict],
) -> WorkoutPlan:
    """Creates when `plan_id` is None. Changed days become a new version."""
    require_library(context)
    _lock(session, context)
    tenant_id = context.tenant.id
    if plan_id:
        plan = get_plan(session, tenant_id, plan_id)
        if not may_edit(context, plan):
            raise ForbiddenError("Only its author or an owner or admin can change this.")
        latest = versions(session, plan)[0]
    else:
        plan = WorkoutPlan(
            id=uuid.uuid4(), tenant_id=tenant_id, created_by_id=context.membership.id
        )
        latest = None
    content = _days(session, tenant_id, days, latest.days if latest else [])
    _save_named(
        session,
        plan,
        {"name": name, "goal": goal},
        "uq_workout_plans_tenant_id_name",
        "A plan with that name already exists.",
    )
    if latest is None or latest.days != content:
        session.add(
            PlanVersion(
                tenant_id=tenant_id,
                plan_id=plan.id,
                number=latest.number + 1 if latest else 1,
                days=content,
                created_by_name=context.membership.full_name,
            )
        )
    session.commit()
    return plan


def set_plan_active(
    session: Session, context: TenantContext, plan_id: uuid.UUID, active: bool
) -> WorkoutPlan:
    require_library(context)
    _lock(session, context)
    plan = get_plan(session, context.tenant.id, plan_id)
    if not may_edit(context, plan):
        raise ForbiddenError("Only its author or an owner or admin can change this.")
    plan.is_active = active
    session.commit()
    return plan


# --- assignment --------------------------------------------------------------------------


def assignments(session: Session, member: Member) -> list[tuple[PlanAssignment, PlanVersion]]:
    """Newest first, the current one (if any) leading."""
    rows = session.execute(
        select(PlanAssignment, PlanVersion)
        .join(PlanVersion, PlanVersion.id == PlanAssignment.version_id)
        .where(PlanAssignment.member_id == member.id)
        .order_by(PlanAssignment.ended_at.desc().nulls_first(), PlanAssignment.started_at.desc())
    )
    return [(a, v) for a, v in rows]


def _current(session: Session, member: Member) -> PlanAssignment | None:
    return session.scalars(
        select(PlanAssignment).where(
            PlanAssignment.member_id == member.id, PlanAssignment.ended_at.is_(None)
        )
    ).one_or_none()


def _end(assignment: PlanAssignment, context: TenantContext, reason: str) -> None:
    assignment.ended_at = now()
    assignment.ended_by_name = context.membership.full_name
    assignment.end_reason = reason


def assign(
    session: Session, context: TenantContext, member_id: uuid.UUID, plan_id: uuid.UUID
) -> None:
    """Gives the member the plan's latest version. Also how they move to a newer one."""
    _lock(session, context)
    member = reach(session, context, member_id)
    if member.status == MemberStatus.ARCHIVED:
        raise ConflictError("Restore the member first.", code="member_archived")
    plan = get_plan(session, context.tenant.id, plan_id)
    if not plan.is_active:
        raise ConflictError("That plan is retired.", code="plan_inactive")
    latest = versions(session, plan)[0]
    current = _current(session, member)
    if current:
        if current.version_id == latest.id:
            raise ConflictError("The member already has this plan.", code="already_assigned")
        same = session.get_one(PlanVersion, current.version_id).plan_id == plan.id
        _end(current, context, "Updated to a newer version." if same else "Replaced.")
        session.flush()  # the old row must stop being current before the new one is inserted
    session.add(
        PlanAssignment(
            tenant_id=context.tenant.id,
            member_id=member.id,
            version_id=latest.id,
            started_at=now(),
            assigned_by_name=context.membership.full_name,
        )
    )
    session.commit()


def end_assignment(
    session: Session, context: TenantContext, member_id: uuid.UUID, reason: str
) -> None:
    _lock(session, context)
    member = reach(session, context, member_id)
    current = _current(session, member)
    if current is None:
        raise ConflictError("The member has no plan.", code="not_assigned")
    _end(current, context, reason)
    session.commit()


# --- what the member did -----------------------------------------------------------------


def local_date(context: TenantContext, moment: dt.datetime) -> dt.date:
    return moment.astimezone(ZoneInfo(context.tenant.timezone)).date()


def record_workout(
    session: Session,
    context: TenantContext,
    member_id: uuid.UUID,
    *,
    assignment_id: uuid.UUID,
    day_number: int,
    performed_on: dt.date,
    skipped: list[int],
    effort: int | None,
    feedback: str | None,
) -> None:
    _lock(session, context)
    member = reach(session, context, member_id)
    found = next(((a, v) for a, v in assignments(session, member) if a.id == assignment_id), None)
    if found is None:
        raise NotFoundError("Assignment not found.")
    assignment, version = found
    first = local_date(context, assignment.started_at)
    last = members.today(context.tenant)
    if assignment.ended_at:
        last = local_date(context, assignment.ended_at)
    if not first <= performed_on <= last:
        raise AppError("The date must fall while the member had this plan.", code="invalid_date")
    if not 1 <= day_number <= len(version.days):
        raise AppError("The plan has no such day.", code="unknown_day")
    day = version.days[day_number - 1]
    total = len(day["items"])
    if len(set(skipped)) != len(skipped) or not all(1 <= n <= total for n in skipped):
        raise AppError("Unknown exercise in the list of skipped ones.", code="unknown_exercise")
    log = WorkoutLog(
        tenant_id=context.tenant.id,
        member_id=member.id,
        assignment_id=assignment.id,
        day_number=day_number,
        day_name=day["name"],
        performed_on=performed_on,
        exercises_done=total - len(skipped),
        exercises_total=total,
        skipped=[day["items"][n - 1]["name"] for n in sorted(skipped)],
        effort=effort,
        feedback=feedback,
        recorded_by_name=context.membership.full_name,
    )
    try:
        with session.begin_nested():
            session.add(log)
    except IntegrityError as error:
        if error.orig.diag.constraint_name != "uq_workout_logs_once":
            raise
        raise ConflictError(
            "That day is already recorded for that date.", code="already_recorded"
        ) from error
    session.commit()


def record_measurement(
    session: Session,
    context: TenantContext,
    member_id: uuid.UUID,
    measured_on: dt.date,
    values: dict,
) -> None:
    _lock(session, context)
    member = reach(session, context, member_id)
    if member.status == MemberStatus.ARCHIVED:
        raise ConflictError("Restore the member first.", code="member_archived")
    if measured_on > members.today(context.tenant):
        raise AppError("The date cannot be in the future.", code="invalid_date")
    session.add(
        Measurement(
            tenant_id=context.tenant.id,
            member_id=member.id,
            measured_on=measured_on,
            recorded_by_name=context.membership.full_name,
            **values,
        )
    )
    session.commit()


def void(
    session: Session,
    context: TenantContext,
    member_id: uuid.UUID,
    model: type[WorkoutLog] | type[Measurement],
    record_id: uuid.UUID,
    reason: str,
) -> None:
    _lock(session, context)
    member = reach(session, context, member_id)
    record = session.scalars(
        select(model).where(model.id == record_id, model.member_id == member.id)
    ).one_or_none()
    if record is None:
        raise NotFoundError("Record not found.")
    if record.cancelled_at:
        raise ConflictError("Already removed.", code="invalid_transition")
    record.cancelled_at = now()
    record.cancelled_by_name = context.membership.full_name
    record.cancel_reason = reason
    session.commit()


def recent_logs(session: Session, member: Member) -> list[WorkoutLog]:
    query = (
        select(WorkoutLog)
        .where(WorkoutLog.member_id == member.id, WorkoutLog.cancelled_at.is_(None))
        .order_by(WorkoutLog.performed_on.desc(), WorkoutLog.created_at.desc())
        .limit(RECENT)
    )
    return list(session.scalars(query))


def weekly(session: Session, context: TenantContext, member: Member) -> list[dict]:
    """Workouts and exercises done in each of the last weeks, oldest first."""
    today = members.today(context.tenant)
    this_week = today - dt.timedelta(days=(today.weekday() - context.tenant.week_starts_on) % 7)
    starts = [this_week - dt.timedelta(weeks=n) for n in reversed(range(TREND_WEEKS))]
    weeks = {
        s: {"week_start": s, "workouts": 0, "exercises_done": 0, "exercises_total": 0}
        for s in starts
    }
    logs = session.scalars(
        select(WorkoutLog).where(
            WorkoutLog.member_id == member.id,
            WorkoutLog.cancelled_at.is_(None),
            WorkoutLog.performed_on >= starts[0],
        )
    )
    for log in logs:
        week = weeks[starts[min((log.performed_on - starts[0]).days // 7, TREND_WEEKS - 1)]]
        week["workouts"] += 1
        week["exercises_done"] += log.exercises_done
        week["exercises_total"] += log.exercises_total
    return list(weeks.values())


def measurements(session: Session, member: Member) -> list[Measurement]:
    """Oldest first, so a trend reads downwards."""
    query = (
        select(Measurement)
        .where(Measurement.member_id == member.id, Measurement.cancelled_at.is_(None))
        .order_by(Measurement.measured_on, Measurement.created_at)
    )
    return list(session.scalars(query))
