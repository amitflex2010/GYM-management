"""The exercise library, workout plans, and each member's workouts and measurements."""

import uuid
from typing import Annotated

from fastapi import APIRouter

from app.api.deps import DbSession, require_in_any_branch
from app.api.v1.workout_schemas import (
    AssignmentOut,
    AssignPlanIn,
    CurrentPlanOut,
    EndPlanIn,
    ExerciseIn,
    ExerciseOut,
    ExercisePatchIn,
    LogOut,
    MeasurementIn,
    MeasurementOut,
    MemberWorkoutsOut,
    PlanActiveIn,
    PlanDetailOut,
    PlanIn,
    PlanOut,
    VersionOut,
    VoidIn,
    WeekOut,
    WorkoutIn,
)
from app.core.responses import DataResponse
from app.modules.access import service as access
from app.modules.access.permissions import Permission
from app.modules.members import service as members
from app.modules.members.models import Member
from app.modules.workouts import service as workouts
from app.modules.workouts.models import Exercise, Measurement, WorkoutLog, WorkoutPlan

router = APIRouter(prefix="/tenants/{tenant_id}", tags=["workouts"])

# Which of the staff may do what depends on the record, so the service decides.
Staff = Annotated[access.TenantContext, require_in_any_branch(Permission.TENANT_READ)]


def _exercise(context: access.TenantContext, found: Exercise) -> ExerciseOut:
    out = ExerciseOut.model_validate(found)
    out.editable = workouts.may_edit(context, found)
    return out


def _plan(db: DbSession, context: access.TenantContext, plan: WorkoutPlan, detail=False):
    history = workouts.versions(db, plan)
    fields = {
        "id": plan.id,
        "name": plan.name,
        "goal": plan.goal,
        "is_active": plan.is_active,
        "editable": workouts.may_edit(context, plan),
        "version": history[0].number,
        "days": history[0].days,
    }
    if not detail:
        return PlanOut(**fields)
    return PlanDetailOut(
        **fields,
        versions=[
            VersionOut(
                number=v.number,
                created_at=v.created_at,
                created_by_name=v.created_by_name,
                days=v.days,
            )
            for v in history
        ],
    )


@router.get("/exercises", response_model=DataResponse[list[ExerciseOut]])
def list_exercises(context: Staff, db: DbSession):
    workouts.require_library(context)
    found = workouts.list_exercises(db, context.tenant.id)
    return DataResponse(data=[_exercise(context, e) for e in found])


@router.post("/exercises", status_code=201, response_model=DataResponse[ExerciseOut])
def create_exercise(body: ExerciseIn, context: Staff, db: DbSession):
    found = workouts.save_exercise(db, context, None, body.model_dump())
    return DataResponse(data=_exercise(context, found))


@router.patch("/exercises/{exercise_id}", response_model=DataResponse[ExerciseOut])
def update_exercise(exercise_id: uuid.UUID, body: ExercisePatchIn, context: Staff, db: DbSession):
    changes = body.model_dump(exclude_unset=True)
    found = workouts.save_exercise(db, context, exercise_id, changes)
    return DataResponse(data=_exercise(context, found))


@router.get("/workout-plans", response_model=DataResponse[list[PlanOut]])
def list_plans(context: Staff, db: DbSession):
    workouts.require_library(context)
    found = workouts.list_plans(db, context.tenant.id)
    return DataResponse(data=[_plan(db, context, p) for p in found])


@router.get("/workout-plans/{workout_plan_id}", response_model=DataResponse[PlanDetailOut])
def get_plan(workout_plan_id: uuid.UUID, context: Staff, db: DbSession):
    workouts.require_library(context)
    plan = workouts.get_plan(db, context.tenant.id, workout_plan_id)
    return DataResponse(data=_plan(db, context, plan, detail=True))


@router.post("/workout-plans", status_code=201, response_model=DataResponse[PlanOut])
def create_plan(body: PlanIn, context: Staff, db: DbSession):
    plan = workouts.save_plan(db, context, None, **body.model_dump())
    return DataResponse(data=_plan(db, context, plan))


@router.put("/workout-plans/{workout_plan_id}", response_model=DataResponse[PlanOut])
def update_plan(workout_plan_id: uuid.UUID, body: PlanIn, context: Staff, db: DbSession):
    plan = workouts.save_plan(db, context, workout_plan_id, **body.model_dump())
    return DataResponse(data=_plan(db, context, plan))


@router.patch("/workout-plans/{workout_plan_id}", response_model=DataResponse[PlanOut])
def set_plan_active(workout_plan_id: uuid.UUID, body: PlanActiveIn, context: Staff, db: DbSession):
    plan = workouts.set_plan_active(db, context, workout_plan_id, body.is_active)
    return DataResponse(data=_plan(db, context, plan))


# --- a member's workouts -----------------------------------------------------------------


def _member_view(
    db: DbSession, context: access.TenantContext, member_id: uuid.UUID
) -> DataResponse[MemberWorkoutsOut]:
    return DataResponse(data=workouts_of(db, context, workouts.reach(db, context, member_id)))


def workouts_of(db: DbSession, context: access.TenantContext, member: Member) -> MemberWorkoutsOut:
    plans = {p.id: p for p in workouts.list_plans(db, context.tenant.id)}
    current, history = None, []
    for assignment, version in workouts.assignments(db, member):
        plan = plans[version.plan_id]
        ended = assignment.ended_at
        fields = {
            "id": assignment.id,
            "plan_id": plan.id,
            "plan_name": plan.name,
            "version": version.number,
            "started_on": workouts.local_date(context, assignment.started_at),
            "ended_on": workouts.local_date(context, ended) if ended else None,
            "assigned_by_name": assignment.assigned_by_name,
            "end_reason": assignment.end_reason,
        }
        if ended:
            history.append(AssignmentOut(**fields))
        else:
            current = CurrentPlanOut(
                **fields,
                goal=plan.goal,
                newer_version=workouts.versions(db, plan)[0].number > version.number,
                days=version.days,
            )
    return MemberWorkoutsOut(
        member_id=member.id,
        member_code=member.code,
        full_name=member.full_name,
        today=members.today(context.tenant),
        current=current,
        history=history,
        logs=[LogOut.model_validate(x) for x in workouts.recent_logs(db, member)],
        weeks=[WeekOut(**w) for w in workouts.weekly(db, context, member)],
        measurements=[MeasurementOut.model_validate(x) for x in workouts.measurements(db, member)],
    )


@router.get("/members/{member_id}/workouts", response_model=DataResponse[MemberWorkoutsOut])
def member_workouts(member_id: uuid.UUID, context: Staff, db: DbSession):
    return _member_view(db, context, member_id)


@router.put("/members/{member_id}/workouts/plan", response_model=DataResponse[MemberWorkoutsOut])
def assign_plan(member_id: uuid.UUID, body: AssignPlanIn, context: Staff, db: DbSession):
    workouts.assign(db, context, member_id, body.workout_plan_id)
    return _member_view(db, context, member_id)


@router.post(
    "/members/{member_id}/workouts/plan/end", response_model=DataResponse[MemberWorkoutsOut]
)
def end_plan(member_id: uuid.UUID, body: EndPlanIn, context: Staff, db: DbSession):
    workouts.end_assignment(db, context, member_id, body.reason)
    return _member_view(db, context, member_id)


@router.post(
    "/members/{member_id}/workouts/logs",
    status_code=201,
    response_model=DataResponse[MemberWorkoutsOut],
)
def record_workout(member_id: uuid.UUID, body: WorkoutIn, context: Staff, db: DbSession):
    workouts.record_workout(db, context, member_id, **body.model_dump())
    return _member_view(db, context, member_id)


@router.post(
    "/members/{member_id}/workouts/logs/{log_id}/cancel",
    response_model=DataResponse[MemberWorkoutsOut],
)
def void_workout(
    member_id: uuid.UUID, log_id: uuid.UUID, body: VoidIn, context: Staff, db: DbSession
):
    workouts.void(db, context, member_id, WorkoutLog, log_id, body.reason)
    return _member_view(db, context, member_id)


@router.post(
    "/members/{member_id}/measurements",
    status_code=201,
    response_model=DataResponse[MemberWorkoutsOut],
)
def record_measurement(member_id: uuid.UUID, body: MeasurementIn, context: Staff, db: DbSession):
    values = body.model_dump()
    measured_on = values.pop("measured_on")
    workouts.record_measurement(db, context, member_id, measured_on, values)
    return _member_view(db, context, member_id)


@router.post(
    "/members/{member_id}/measurements/{measurement_id}/cancel",
    response_model=DataResponse[MemberWorkoutsOut],
)
def void_measurement(
    member_id: uuid.UUID,
    measurement_id: uuid.UUID,
    body: VoidIn,
    context: Staff,
    db: DbSession,
):
    workouts.void(db, context, member_id, Measurement, measurement_id, body.reason)
    return _member_view(db, context, member_id)
