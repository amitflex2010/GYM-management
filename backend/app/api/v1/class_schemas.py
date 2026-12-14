import datetime as dt
import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.api.v1.config_schemas import Short, Time, _Patch
from app.api.v1.schemas import Input, Output

Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Places = Annotated[int, Field(ge=1, le=500)]
Minutes = Annotated[int, Field(ge=5, le=480)]


class SettingsBody(Input, Output):
    booking_days_ahead: Annotated[int, Field(ge=0, le=366)]
    cancel_cutoff_minutes: Annotated[int, Field(ge=0, le=10080)]
    max_upcoming: Annotated[int, Field(ge=1, le=100)]
    max_per_day: Annotated[int, Field(ge=1, le=20)]
    waitlist_size: Annotated[int, Field(ge=0, le=100)]


class TypeIn(Input):
    name: Short
    category_id: uuid.UUID | None = None
    description: Annotated[str, StringConstraints(max_length=1000)] | None = None
    duration_minutes: Minutes
    capacity: Places


class TypePatchIn(_Patch):
    _required = ("name", "duration_minutes", "capacity", "is_active")

    name: Short | None = None
    category_id: uuid.UUID | None = None
    description: Annotated[str, StringConstraints(max_length=1000)] | None = None
    duration_minutes: Minutes | None = None
    capacity: Places | None = None
    is_active: bool | None = None


class TypeOut(Output):
    id: uuid.UUID
    name: str
    category_id: uuid.UUID | None
    description: str | None
    duration_minutes: int
    capacity: int
    is_active: bool


class ScheduleIn(Input):
    class_type_id: uuid.UUID
    trainer_id: uuid.UUID
    date: dt.date
    starts: Time
    capacity: Places | None = None
    room: Short | None = None
    repeat_until: dt.date | None = None


class SessionPatchIn(_Patch):
    _required = ("trainer_id", "capacity")

    trainer_id: uuid.UUID | None = None
    capacity: Places | None = None
    room: Short | None = None


class CancelSessionIn(Input):
    reason: Reason
    later: bool = False


class BookIn(Input):
    member_id: uuid.UUID


class CancelBookingIn(Input):
    reason: Reason | None = None


class MarkIn(Input):
    status: Literal["attended", "no_show", "booked"]


class SessionOut(BaseModel):
    id: uuid.UUID
    class_type_id: uuid.UUID
    name: str
    branch_id: uuid.UUID
    branch_name: str
    trainer_id: uuid.UUID
    trainer_name: str
    room: str | None
    date: dt.date
    starts: str
    ends: str
    capacity: int
    booked: int
    waiting: int
    status: str
    cancel_reason: str | None
    repeats: bool
    warnings: list[str]


class SkippedOut(BaseModel):
    date: dt.date
    reason: str


class ScheduledOut(BaseModel):
    created: list[SessionOut]
    skipped: list[SkippedOut]


class BookingOut(BaseModel):
    id: uuid.UUID
    member_id: uuid.UUID
    member_code: str
    full_name: str
    phone: str
    status: str
    late_cancel: bool
    promoted: bool
    # Why they may no longer attend, if their membership changed since booking.
    problem: str | None


class RosterOut(BaseModel):
    session: SessionOut
    bookings: list[BookingOut]


class BookingCandidateOut(BaseModel):
    member_id: uuid.UUID
    member_code: str
    full_name: str
    problem: str | None


class MemberBookingOut(BaseModel):
    id: uuid.UUID
    session_id: uuid.UUID
    name: str
    branch_name: str
    date: dt.date
    starts: str
    status: str
    late_cancel: bool
