import datetime as dt
import uuid
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, model_validator

from app.api.v1.config_schemas import Short, Website, _Patch
from app.api.v1.schemas import Input, Output
from app.modules.workouts.models import MEASURES

Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Instructions = Annotated[str, StringConstraints(max_length=4000)]
Goal = Annotated[str, StringConstraints(max_length=1000)]
Measure = Annotated[Decimal, Field(gt=0, le=500, decimal_places=1)]


class ExerciseIn(Input):
    name: Short
    category_id: uuid.UUID | None = None
    instructions: Instructions | None = None
    media_url: Website | None = None


class ExercisePatchIn(_Patch):
    _required = ("name", "is_active")

    name: Short | None = None
    category_id: uuid.UUID | None = None
    instructions: Instructions | None = None
    media_url: Website | None = None
    is_active: bool | None = None


class ExerciseOut(Output):
    id: uuid.UUID
    name: str
    category_id: uuid.UUID | None
    instructions: str | None
    media_url: str | None
    is_active: bool
    editable: bool = False


class Prescription(BaseModel):
    sets: Annotated[int, Field(ge=1, le=20)] | None = None
    reps: Annotated[str, StringConstraints(max_length=20)] | None = None  # "10" or "8-12"
    duration_seconds: Annotated[int, Field(ge=1, le=14400)] | None = None
    weight_kg: Annotated[float, Field(ge=0, le=500)] | None = None
    rest_seconds: Annotated[int, Field(ge=0, le=3600)] | None = None
    notes: Annotated[str, StringConstraints(max_length=300)] | None = None


class ItemIn(Prescription, Input):
    exercise_id: uuid.UUID


class DayIn(Input):
    name: Short
    items: Annotated[list[ItemIn], Field(min_length=1, max_length=30)]


class PlanIn(Input):
    name: Short
    goal: Goal | None = None
    days: Annotated[list[DayIn], Field(min_length=1, max_length=14)]


class PlanActiveIn(Input):
    is_active: bool


class ItemOut(Prescription):
    exercise_id: uuid.UUID
    name: str


class DayOut(BaseModel):
    name: str
    items: list[ItemOut]


class PlanOut(BaseModel):
    id: uuid.UUID
    name: str
    goal: str | None
    is_active: bool
    editable: bool
    version: int
    days: list[DayOut]


class VersionOut(BaseModel):
    number: int
    created_at: dt.datetime
    created_by_name: str
    days: list[DayOut]


class PlanDetailOut(PlanOut):
    versions: list[VersionOut]


class AssignPlanIn(Input):
    workout_plan_id: uuid.UUID


class EndPlanIn(Input):
    reason: Reason


class WorkoutIn(Input):
    assignment_id: uuid.UUID
    day_number: Annotated[int, Field(ge=1, le=14)]
    performed_on: dt.date
    skipped: Annotated[list[int], Field(max_length=30)] = []  # positions in the day, from 1
    effort: Annotated[int, Field(ge=1, le=5)] | None = None
    feedback: Annotated[str, StringConstraints(max_length=1000)] | None = None


class MeasurementIn(Input):
    measured_on: dt.date
    weight_kg: Measure | None = None
    body_fat_percent: Annotated[Decimal, Field(gt=0, lt=100, decimal_places=1)] | None = None
    waist_cm: Measure | None = None
    chest_cm: Measure | None = None
    hips_cm: Measure | None = None
    arm_cm: Measure | None = None
    thigh_cm: Measure | None = None
    notes: Annotated[str, StringConstraints(max_length=500)] | None = None

    @model_validator(mode="after")
    def something_measured(self):
        if all(getattr(self, name) is None for name in MEASURES):
            raise ValueError("Enter at least one measurement.")
        return self


class VoidIn(Input):
    reason: Reason


class AssignmentOut(BaseModel):
    id: uuid.UUID
    plan_id: uuid.UUID
    plan_name: str
    version: int
    started_on: dt.date
    ended_on: dt.date | None
    assigned_by_name: str
    end_reason: str | None


class CurrentPlanOut(AssignmentOut):
    goal: str | None
    newer_version: bool
    days: list[DayOut]


class LogOut(Output):
    id: uuid.UUID
    performed_on: dt.date
    day_name: str
    exercises_done: int
    exercises_total: int
    skipped: list[str]
    effort: int | None
    feedback: str | None
    recorded_by_name: str


class WeekOut(BaseModel):
    week_start: dt.date
    workouts: int
    exercises_done: int
    exercises_total: int


class MeasurementOut(Output):
    id: uuid.UUID
    measured_on: dt.date
    weight_kg: float | None
    body_fat_percent: float | None
    waist_cm: float | None
    chest_cm: float | None
    hips_cm: float | None
    arm_cm: float | None
    thigh_cm: float | None
    notes: str | None
    recorded_by_name: str


class MemberWorkoutsOut(BaseModel):
    member_id: uuid.UUID
    member_code: str
    full_name: str
    today: dt.date  # at the gym; the browser's date may differ
    current: CurrentPlanOut | None
    history: list[AssignmentOut]
    logs: list[LogOut]
    weeks: list[WeekOut]
    measurements: list[MeasurementOut]
