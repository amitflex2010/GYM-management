import datetime as dt
import uuid
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, model_validator

from app.api.v1.config_schemas import Phone, Short, Time
from app.api.v1.schemas import Input, RoleOut
from app.modules.staff.models import Engagement, EngagementStatus

Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class StaffProfileIn(Input):
    """The whole profile: anything left out is cleared."""

    phone: Phone | None = None
    job_title: Short | None = None
    engagement: Engagement | None = None
    engagement_status: EngagementStatus = EngagementStatus.ACTIVE
    started_on: dt.date | None = None
    ended_on: dt.date | None = None
    notes: Text | None = None
    bio: Text | None = None
    skills: Annotated[list[Short], Field(max_length=30)] = []
    specialization_ids: Annotated[list[uuid.UUID], Field(max_length=30)] = []


class ShiftIn(Input):
    branch_id: uuid.UUID
    weekday: Annotated[int, Field(ge=0, le=6)]
    starts: Time
    ends: Time

    @model_validator(mode="after")
    def ends_after_start(self):
        if self.ends <= self.starts:
            raise ValueError("A shift ends after it starts. Enter overnight work as two shifts.")
        return self


class ShiftsIn(Input):
    shifts: Annotated[list[ShiftIn], Field(max_length=50)]


class AssignIn(Input):
    trainer_id: uuid.UUID
    reason: Reason | None = None


class UnassignIn(Input):
    reason: Reason


class ShiftOut(BaseModel):
    staff_id: uuid.UUID
    full_name: str
    branch_id: uuid.UUID
    branch_name: str
    weekday: int
    starts: str
    ends: str
    warnings: list[str]


class StaffOut(BaseModel):
    """What colleagues may see."""

    id: uuid.UUID
    full_name: str
    status: str
    roles: list[RoleOut]
    job_title: str | None
    engagement_status: str
    bio: str | None
    skills: list[str]
    specializations: list[str]
    members: int
    manageable: bool


class StaffDetailOut(StaffOut):
    phone: str | None
    engagement: str | None
    started_on: dt.date | None
    ended_on: dt.date | None
    notes: str | None
    specialization_ids: list[uuid.UUID]
    shifts: list[ShiftOut]
    ai_access: bool


class AiAccessIn(BaseModel):
    enabled: bool


class TrainerOut(BaseModel):
    id: uuid.UUID
    full_name: str
    specializations: list[str]
    members: int


class AssignmentOut(BaseModel):
    trainer_id: uuid.UUID
    trainer_name: str
    started_at: dt.datetime
    assigned_by_name: str
    ended_at: dt.datetime | None
    ended_by_name: str | None
    end_reason: str | None


class MemberTrainerOut(BaseModel):
    current: AssignmentOut | None
    # False when the current trainer can no longer train this member.
    current_available: bool
    history: list[AssignmentOut]


class MyMemberOut(BaseModel):
    id: uuid.UUID
    member_code: str
    full_name: str
    phone: str
    status: str


class MyVisitOut(BaseModel):
    visit_date: dt.date
    in_time: str
    branch_name: str


class MyMemberDetailOut(MyMemberOut):
    """No address, documents or money: only what is needed to train someone safely."""

    emergency_contact_name: str | None
    emergency_contact_phone: str | None
    may_train: bool
    membership: str
    visits: list[MyVisitOut]
