"""What the member portal returns. Deliberately narrower than what staff see: no one else's
names, no internal notes and no record of who at the gym did what."""

import datetime as dt
import uuid
from decimal import Decimal

from app.api.v1.plan_schemas import MembershipViewOut
from app.api.v1.schemas import Output


class PortalMemberOut(Output):
    id: uuid.UUID
    code: str
    full_name: str
    status: str
    joined_on: dt.date
    home_branch_name: str
    phone: str
    email: str | None


class PortalBookingOut(Output):
    id: uuid.UUID
    session_id: uuid.UUID
    name: str
    branch_name: str
    date: dt.date
    starts: str
    ends: str
    status: str
    late_cancel: bool


class PortalHomeOut(Output):
    today: dt.date
    member: PortalMemberOut
    membership: MembershipViewOut
    currency: str
    outstanding: Decimal
    credit: Decimal
    upcoming: list[PortalBookingOut]
    visits_last_30_days: int
    last_visit: dt.datetime | None


class MyBookingOut(Output):
    id: uuid.UUID
    status: str  # booked or waitlisted


class PortalClassOut(Output):
    id: uuid.UUID
    name: str
    branch_id: uuid.UUID
    branch_name: str
    trainer_name: str
    room: str | None
    date: dt.date
    starts: str
    ends: str
    capacity: int
    booked: int
    waiting: int
    mine: MyBookingOut | None
    # Why this member cannot book it; empty when they can (or can join the waitlist).
    problem: str | None
    full: bool


class PortalTimetableOut(Output):
    branch_id: uuid.UUID
    branch_name: str
    booking_days_ahead: int
    cancel_cutoff_minutes: int
    classes: list[PortalClassOut]


class PortalVisitOut(Output):
    id: uuid.UUID
    branch_name: str
    visit_date: dt.date
    in_time: str
    out_time: str | None
    duration_minutes: int | None


class PortalMessageOut(Output):
    id: uuid.UUID
    kind: str
    subject: str
    sent_at: dt.datetime | None


class PortalAccessOut(Output):
    """A member's sign-in for the portal, as staff see it."""

    status: str  # none, invited, active or inactive
    email: str | None
