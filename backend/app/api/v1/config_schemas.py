"""Bodies for gym profile, branches and configuration."""

import datetime as dt
import uuid
from typing import Annotated
from zoneinfo import available_timezones

import pycountry
from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    EmailStr,
    Field,
    PlainSerializer,
    StringConstraints,
    model_validator,
)

from app.api.v1.schemas import BranchCode, Input, Name, Output

_TIMEZONES = available_timezones()


def _known_timezone(value: str) -> str:
    if value not in _TIMEZONES:
        raise ValueError("Unknown time zone. Use a name such as Asia/Kolkata.")
    return value


def _known_currency(value: str) -> str:
    if not pycountry.currencies.get(alpha_3=value):
        raise ValueError("Unknown ISO 4217 currency code.")
    return value


def _known_country(value: str) -> str:
    if not pycountry.countries.get(alpha_2=value):
        raise ValueError("Unknown ISO 3166 country code.")
    return value


def _parse_time(value):
    """ "HH:MM" to minutes after midnight; 24:00 is the end of the day."""
    if isinstance(value, str):
        hours, separator, minutes = value.partition(":")
        if separator and len(hours) == 2 and len(minutes) == 2 and (hours + minutes).isdigit():
            total = int(hours) * 60 + int(minutes)
            if int(minutes) < 60 and total <= 1440:
                return total
    raise ValueError("Use HH:MM, from 00:00 to 24:00.")


def format_time(minute: int) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}"


Time = Annotated[int, BeforeValidator(_parse_time), PlainSerializer(format_time, return_type=str)]
Timezone = Annotated[str, AfterValidator(_known_timezone)]
Currency = Annotated[str, AfterValidator(_known_currency)]
Country = Annotated[str, AfterValidator(_known_country)]
Locale = Annotated[str, StringConstraints(pattern=r"^[a-z]{2,3}(-[A-Z]{2})?$")]
Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Phone = Annotated[str, StringConstraints(pattern=r"^\+?[0-9 ()-]{5,30}$")]
Website = Annotated[str, StringConstraints(max_length=200, pattern=r"^https?://[^\s]+$")]


class ContactAddressIn(Input):
    contact_email: EmailStr | None = None
    contact_phone: Phone | None = None
    address_line1: Line | None = None
    address_line2: Line | None = None
    city: Short | None = None
    state: Short | None = None
    postal_code: Annotated[str, StringConstraints(max_length=20)] | None = None
    country_code: Country | None = None


class _Patch(Input):
    """Only the fields sent are changed. Null clears a field, where the field is optional."""

    _required: tuple[str, ...] = ()

    @model_validator(mode="after")
    def required_fields_cannot_be_cleared(self):
        for name in self._required:
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} cannot be empty.")
        return self


class ProfileIn(ContactAddressIn, _Patch):
    _required = ("name", "timezone", "currency", "locale", "week_starts_on")

    name: Name | None = None
    legal_name: Line | None = None
    website: Website | None = None
    tax_id: Annotated[str, StringConstraints(max_length=50)] | None = None
    timezone: Timezone | None = None
    currency: Currency | None = None
    locale: Locale | None = None
    week_starts_on: Annotated[int, Field(ge=0, le=6)] | None = None


class ContactAddressOut(Output):
    contact_email: str | None
    contact_phone: str | None
    address_line1: str | None
    address_line2: str | None
    city: str | None
    state: str | None
    postal_code: str | None
    country_code: str | None


class RegionalOut(Output):
    """How this gym reads dates and money. Nothing else from the profile."""

    timezone: str
    currency: str
    locale: str


class ProfileOut(ContactAddressOut):
    name: str
    slug: str
    legal_name: str | None
    website: str | None
    tax_id: str | None
    timezone: str
    currency: str
    locale: str
    week_starts_on: int


class CreateBranchIn(ContactAddressIn):
    name: Name
    code: BranchCode
    timezone: Timezone | None = None


class UpdateBranchIn(ContactAddressIn, _Patch):
    _required = ("name",)

    name: Name | None = None
    timezone: Timezone | None = None  # null: same as the gym


class BranchOut(ContactAddressOut):
    id: uuid.UUID
    name: str
    code: str
    status: str
    timezone: str | None
    has_own_hours: bool


class IntervalIn(Input):
    weekday: Annotated[int, Field(ge=0, le=6)]  # 0 = Monday
    opens: Time
    closes: Time

    @model_validator(mode="after")
    def opens_before_closing(self):
        if self.opens >= self.closes:
            raise ValueError("Opening must be before closing. Split overnight hours in two.")
        return self


class ScheduleIn(Input):
    intervals: Annotated[list[IntervalIn], Field(max_length=50)]


class IntervalOut(BaseModel):
    weekday: int
    opens: str
    closes: str


class ScheduleOut(BaseModel):
    follows_gym: bool
    intervals: list[IntervalOut]


class HolidayIn(Input):
    date: dt.date
    name: Short
    branch_id: uuid.UUID | None = None
    opens: Time | None = None
    closes: Time | None = None

    @model_validator(mode="after")
    def times_come_in_pairs(self):
        if (self.opens is None) != (self.closes is None):
            raise ValueError("Give both opening and closing times, or neither.")
        if self.opens is not None and self.opens >= self.closes:
            raise ValueError("Opening must be before closing.")
        return self


class HolidayOut(BaseModel):
    id: uuid.UUID
    date: dt.date
    name: str
    branch_id: uuid.UUID | None
    opens: str | None
    closes: str | None


class OpenPeriod(BaseModel):
    opens: str
    closes: str


class DayHoursOut(BaseModel):
    date: dt.date
    source: str
    holiday_name: str | None
    is_closed: bool
    intervals: list[OpenPeriod]


Window = Annotated[int, Field(ge=0, le=1440)]
Days = Annotated[int, Field(ge=0, le=90)]


class GymPolicyIn(Input):
    checkout_required: bool
    duplicate_checkin_window_minutes: Window
    allow_checkin_outside_hours: bool
    membership_grace_days: Days
    expiry_reminder_days: Days


class BranchPolicyIn(Input):
    """Null means "use the gym default"."""

    checkout_required: bool | None = None
    duplicate_checkin_window_minutes: Window | None = None
    allow_checkin_outside_hours: bool | None = None


class GymPolicyOut(BaseModel):
    checkout_required: bool
    duplicate_checkin_window_minutes: int
    allow_checkin_outside_hours: bool
    membership_grace_days: int
    expiry_reminder_days: int


class BranchPolicyOut(BaseModel):
    effective: GymPolicyOut
    overrides: BranchPolicyIn


LookupCode = Annotated[str, StringConstraints(max_length=40, pattern=r"^[a-z0-9]+(_[a-z0-9]+)*$")]
SortOrder = Annotated[int, Field(ge=0, le=1000)]


class CreateLookupIn(Input):
    code: LookupCode
    label: Short
    sort_order: SortOrder | None = None  # default: after the existing entries


class UpdateLookupIn(_Patch):
    _required = ("label", "sort_order", "is_active")

    label: Short | None = None
    sort_order: SortOrder | None = None
    is_active: bool | None = None


class LookupOut(Output):
    id: uuid.UUID
    category: str
    code: str
    label: str
    sort_order: int
    is_active: bool
