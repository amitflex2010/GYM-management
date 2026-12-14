"""Date rules, free of the database so that the boundaries can be tested directly."""

import calendar
import datetime as dt
from enum import StrEnum

from app.modules.memberships.models import DurationUnit, Freeze, Subscription

ONE_DAY = dt.timedelta(days=1)


class Status(StrEnum):
    SCHEDULED = "scheduled"
    ACTIVE = "active"
    FROZEN = "frozen"
    SUSPENDED = "suspended"
    EXPIRED = "expired"
    CANCELLED = "cancelled"
    CHANGED = "changed"


def period_end(start: dt.date, value: int, unit: str) -> dt.date:
    """Last day covered. One month from 5 March ends 4 April.

    Where the target month is too short, it ends on that month's last day: one month from
    31 January ends on the last day of February.
    """
    if unit == DurationUnit.DAYS:
        return start + dt.timedelta(days=value - 1)
    year, month = divmod(start.year * 12 + start.month - 1 + value, 12)
    month += 1
    last = calendar.monthrange(year, month)[1]
    if start.day > last:
        return dt.date(year, month, last)
    return dt.date(year, month, start.day) - ONE_DAY


def pending_freeze(subscription: Subscription, today: dt.date) -> Freeze | None:
    """The freeze that is running or still to come."""
    return next((f for f in subscription.freezes if f.end_date >= today), None)


def status_on(subscription: Subscription, today: dt.date) -> Status:
    if subscription.ended_as:
        return Status(subscription.ended_as)
    if today > subscription.end_date:
        return Status.EXPIRED
    if subscription.suspended_on:
        return Status.SUSPENDED
    if today < subscription.start_date:
        return Status.SCHEDULED
    if any(f.start_date <= today <= f.end_date for f in subscription.freezes):
        return Status.FROZEN
    return Status.ACTIVE


def days_remaining(subscription: Subscription, today: dt.date) -> int:
    """Days of use left, today included. Frozen days are not days of use."""
    if subscription.ended_as or today > subscription.end_date:
        return 0
    first = max(today, subscription.start_date)
    frozen = sum(
        max(0, (f.end_date - max(f.start_date, first)).days + 1) for f in subscription.freezes
    )
    return (subscription.end_date - first).days + 1 - frozen


def entitlement(
    member_status: str, subscriptions: list[Subscription], today: dt.date, grace_days: int
) -> tuple[bool, str, Subscription | None]:
    """May this member train today? Check-in must use this."""
    if member_status != "active":
        return False, f"The member is {member_status}.", None
    live = [s for s in subscriptions if not s.ended_as]
    for current in live:
        if current.start_date <= today <= current.end_date:
            status = status_on(current, today)
            if status == Status.ACTIVE:
                return True, "Active membership.", current
            return False, f"The membership is {status}.", current
    lapsed = [
        s
        for s in live
        if s.end_date < today and (today - s.end_date).days <= grace_days and not s.suspended_on
    ]
    if lapsed:
        last = max(lapsed, key=lambda s: s.end_date)
        return True, f"In the grace period: the membership ended on {last.end_date}.", last
    upcoming = [s.start_date for s in live if s.start_date > today]
    if upcoming:
        return False, f"The membership starts on {min(upcoming)}.", None
    return False, "No current membership.", None
