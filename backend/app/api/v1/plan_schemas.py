"""Bodies for membership plan and subscription endpoints."""

import datetime as dt
import uuid
from decimal import Decimal
from typing import Annotated

from pydantic import Field, StringConstraints, model_validator

from app.api.v1.config_schemas import _Patch
from app.api.v1.schemas import Input, Output
from app.modules.memberships.models import DurationUnit

PlanName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Description = Annotated[str, StringConstraints(max_length=1000)]
Benefit = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Price = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
Duration = Annotated[int, Field(ge=1, le=1830)]
FreezeDays = Annotated[int, Field(ge=0, le=366)]


def _check_duration(value: int | None, unit: str | None) -> None:
    if unit == DurationUnit.MONTHS and value and value > 60:
        raise ValueError("A plan lasts at most 60 months.")


class PlanIn(Input):
    name: PlanName
    description: Description | None = None
    duration_value: Duration
    duration_unit: DurationUnit
    price: Price
    benefits: Annotated[list[Benefit], Field(max_length=20)] = []
    branch_ids: Annotated[list[uuid.UUID], Field(max_length=100)] = []  # empty: every branch
    freeze_days_allowed: FreezeDays = 0

    @model_validator(mode="after")
    def duration_is_sensible(self):
        _check_duration(self.duration_value, self.duration_unit)
        return self


class PlanPatchIn(_Patch):
    _required = (
        "name",
        "duration_value",
        "duration_unit",
        "price",
        "benefits",
        "branch_ids",
        "freeze_days_allowed",
        "is_active",
    )

    name: PlanName | None = None
    description: Description | None = None
    duration_value: Duration | None = None
    duration_unit: DurationUnit | None = None
    price: Price | None = None
    benefits: Annotated[list[Benefit], Field(max_length=20)] | None = None
    branch_ids: Annotated[list[uuid.UUID], Field(max_length=100)] | None = None
    freeze_days_allowed: FreezeDays | None = None
    is_active: bool | None = None

    @model_validator(mode="after")
    def duration_is_sensible(self):
        # Both or neither, so that the pair can be checked.
        if ("duration_value" in self.model_fields_set) != (
            "duration_unit" in self.model_fields_set
        ):
            raise ValueError("Send duration_value and duration_unit together.")
        _check_duration(self.duration_value, self.duration_unit)
        return self


class PlanOut(Output):
    id: uuid.UUID
    name: str
    description: str | None
    duration_value: int
    duration_unit: str
    price: Decimal
    benefits: list[str]
    branch_ids: list[uuid.UUID]
    freeze_days_allowed: int
    is_active: bool


class SubscribeIn(Input):
    plan_id: uuid.UUID
    start_date: dt.date | None = None
    price: Price | None = None


class ChangePlanIn(Input):
    plan_id: uuid.UUID
    price: Price | None = None


class FreezeIn(Input):
    start_date: dt.date
    end_date: dt.date
    reason: Annotated[str, StringConstraints(max_length=500)] | None = None


class ReasonIn(Input):
    reason: Reason


class ExtendIn(ReasonIn):
    days: Annotated[int, Field(ge=1, le=365)]


class FreezeOut(Output):
    start_date: dt.date
    end_date: dt.date


class SubscriptionOut(Output):
    id: uuid.UUID
    plan_id: uuid.UUID
    plan_name: str
    kind: str
    status: str
    start_date: dt.date
    end_date: dt.date
    sold_end_date: dt.date
    days_remaining: int
    price: Decimal
    list_price: Decimal
    currency: str
    benefits: list[str]
    branch_ids: list[uuid.UUID]
    freeze_days_allowed: int
    freezes: list[FreezeOut]


class MembershipViewOut(Output):
    entitled: bool
    reason: str
    current_id: uuid.UUID | None
    subscriptions: list[SubscriptionOut]


class RenewalOut(Output):
    member_id: uuid.UUID
    member_code: str
    full_name: str
    phone: str
    plan_name: str
    end_date: dt.date
    status: str
