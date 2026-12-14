import datetime as dt
import uuid

from pydantic import BaseModel, ConfigDict, Field


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class CheckInIn(_In):
    member_id: uuid.UUID
    override_reason: str | None = Field(default=None, max_length=500)


class CancelIn(_In):
    reason: str = Field(min_length=1, max_length=500)


class VisitOut(BaseModel):
    """Times are also given as the branch's clock showed them."""

    id: uuid.UUID
    member_id: uuid.UUID
    member_code: str
    full_name: str
    branch_id: uuid.UUID
    branch_name: str
    visit_date: dt.date
    checked_in_at: dt.datetime
    checked_out_at: dt.datetime | None
    in_time: str
    out_time: str | None
    duration_minutes: int | None
    source: str
    checked_in_by_name: str
    override_reason: str | None
    cancel_reason: str | None


class CheckInOut(BaseModel):
    visit: VisitOut
    duplicate: bool


class CandidateOut(BaseModel):
    """Just enough to pick the right person at the desk."""

    member_id: uuid.UUID
    member_code: str
    full_name: str
    status: str
    home_branch: str
    allowed: bool
    reason: str
    may_override: bool


class BranchCount(BaseModel):
    branch: str
    visits: int


class HourCount(BaseModel):
    hour: int
    visits: int


class DayCount(BaseModel):
    date: dt.date
    visits: int


class SummaryOut(BaseModel):
    date: dt.date
    visits: int
    members: int
    not_checked_out: int
    by_branch: list[BranchCount]
    by_hour: list[HourCount]
    last_7_days: list[DayCount]
