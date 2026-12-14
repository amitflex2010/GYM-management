"""Opening hours, holidays, operating policies, reference data and the logo.

Callers have already checked permission. Writes lock the gym row, so that replacing a
schedule or creating a settings row cannot interleave with another request.
"""

import datetime as dt
import uuid
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, ConflictError, NotFoundError
from app.modules.configuration.models import (
    Holiday,
    LookupCategory,
    LookupValue,
    OpeningHours,
    OperatingPolicy,
    TenantLogo,
)
from app.modules.tenants import service as tenants
from app.modules.tenants.models import Branch, Tenant

POLICY_DEFAULTS = {
    "checkout_required": False,
    "duplicate_checkin_window_minutes": 60,
    "allow_checkin_outside_hours": False,
    "membership_grace_days": 0,
    "expiry_reminder_days": 7,
}
BRANCH_POLICY_FIELDS = (
    "checkout_required",
    "duplicate_checkin_window_minutes",
    "allow_checkin_outside_hours",
)
DEFAULT_LOOKUPS: dict[LookupCategory, tuple[str, ...]] = {
    LookupCategory.PAYMENT_METHOD: ("Cash", "Card", "Bank transfer", "UPI"),
    LookupCategory.CLASS_CATEGORY: ("Strength", "Cardio", "Yoga", "Dance"),
    LookupCategory.TRAINER_SPECIALIZATION: ("Strength training", "Weight loss", "Yoga"),
    LookupCategory.EXERCISE_CATEGORY: ("Strength", "Cardio", "Mobility"),
    LookupCategory.DOCUMENT_TYPE: ("Identity proof", "Medical certificate", "Waiver"),
}
LOGO_MAX_BYTES = 512 * 1024


def _lock_gym(session: Session, tenant_id: uuid.UUID) -> None:
    tenants.get_tenant(session, tenant_id, lock=True)


def _in_scope(column, branch_id: uuid.UUID | None):
    return column.is_(None) if branch_id is None else column == branch_id


# --- opening hours -----------------------------------------------------------------------


@dataclass(frozen=True, order=True)
class Interval:
    weekday: int
    opens_minute: int
    closes_minute: int


def get_schedule(
    session: Session, tenant_id: uuid.UUID, branch_id: uuid.UUID | None
) -> list[Interval]:
    rows = session.scalars(
        select(OpeningHours).where(
            OpeningHours.tenant_id == tenant_id, _in_scope(OpeningHours.branch_id, branch_id)
        )
    )
    return sorted(Interval(r.weekday, r.opens_minute, r.closes_minute) for r in rows)


def _require_no_overlap(intervals: list[Interval]) -> None:
    ordered = sorted(intervals)
    for before, after in zip(ordered, ordered[1:], strict=False):
        if before.weekday == after.weekday and after.opens_minute < before.closes_minute:
            raise AppError(
                "Opening times on the same day must not overlap.", code="overlapping_hours"
            )


def replace_schedule(
    session: Session,
    tenant_id: uuid.UUID,
    branch_id: uuid.UUID | None,
    intervals: list[Interval],
) -> list[Interval]:
    """For a branch this also means it stops following the gym-wide schedule."""
    _require_no_overlap(intervals)
    _lock_gym(session, tenant_id)
    if branch_id:
        tenants.get_branch(session, tenant_id, branch_id).has_own_hours = True
    session.execute(
        delete(OpeningHours).where(
            OpeningHours.tenant_id == tenant_id, _in_scope(OpeningHours.branch_id, branch_id)
        )
    )
    session.add_all(
        OpeningHours(
            tenant_id=tenant_id,
            branch_id=branch_id,
            weekday=i.weekday,
            opens_minute=i.opens_minute,
            closes_minute=i.closes_minute,
        )
        for i in intervals
    )
    session.commit()
    return sorted(intervals)


def follow_gym_schedule(session: Session, tenant_id: uuid.UUID, branch_id: uuid.UUID) -> None:
    _lock_gym(session, tenant_id)
    tenants.get_branch(session, tenant_id, branch_id).has_own_hours = False
    session.execute(
        delete(OpeningHours).where(
            OpeningHours.tenant_id == tenant_id, OpeningHours.branch_id == branch_id
        )
    )
    session.commit()


# --- holidays ----------------------------------------------------------------------------


def list_holidays(
    session: Session,
    tenant_id: uuid.UUID,
    branch_id: uuid.UUID | None,
    start: dt.date | None = None,
    end: dt.date | None = None,
) -> list[Holiday]:
    """Gym-wide holidays, plus those of the given branch."""
    scope = Holiday.branch_id.is_(None)
    if branch_id:
        scope = scope | (Holiday.branch_id == branch_id)
    query = select(Holiday).where(Holiday.tenant_id == tenant_id, scope)
    if start:
        query = query.where(Holiday.date >= start)
    if end:
        query = query.where(Holiday.date <= end)
    return list(session.scalars(query.order_by(Holiday.date, Holiday.branch_id)))


def add_holiday(session: Session, holiday: Holiday) -> Holiday:
    try:
        with session.begin_nested():
            session.add(holiday)
    except IntegrityError as error:
        if "uq_holidays" not in (error.orig.diag.constraint_name or ""):
            raise
        raise ConflictError(
            "There is already a holiday on that date.", code="holiday_exists"
        ) from error
    session.commit()
    return holiday


def get_holiday(session: Session, tenant_id: uuid.UUID, holiday_id: uuid.UUID) -> Holiday:
    holiday = session.scalars(
        select(Holiday).where(Holiday.tenant_id == tenant_id, Holiday.id == holiday_id)
    ).one_or_none()
    if holiday is None:
        raise NotFoundError("Holiday not found.")
    return holiday


def delete_holiday(session: Session, holiday: Holiday) -> None:
    session.delete(holiday)
    session.commit()


# --- what applies on a given day ---------------------------------------------------------


@dataclass(frozen=True)
class DayHours:
    date: dt.date
    source: str  # branch_holiday, gym_holiday, branch_schedule, gym_schedule, not_configured
    holiday_name: str | None
    intervals: list[tuple[int, int]]  # empty means closed


def today_in(tenant: Tenant, branch: Branch) -> dt.date:
    return dt.datetime.now(ZoneInfo(branch.timezone or tenant.timezone)).date()


def hours_on(session: Session, tenant: Tenant, branch: Branch, date: dt.date) -> DayHours:
    """The single rule for when a branch is open. Check-in and classes must use this."""
    holidays = list_holidays(session, tenant.id, branch.id, date, date)
    # A branch's own holiday overrides a gym-wide one on the same date.
    holidays.sort(key=lambda h: h.branch_id is None)
    if holidays:
        h = holidays[0]
        times = [] if h.opens_minute is None else [(h.opens_minute, h.closes_minute)]
        source = "branch_holiday" if h.branch_id else "gym_holiday"
        return DayHours(date, source, h.name, times)

    schedule = get_schedule(session, tenant.id, branch.id if branch.has_own_hours else None)
    if not schedule and not branch.has_own_hours:
        return DayHours(date, "not_configured", None, [])
    source = "branch_schedule" if branch.has_own_hours else "gym_schedule"
    times = [(i.opens_minute, i.closes_minute) for i in schedule if i.weekday == date.weekday()]
    return DayHours(date, source, None, times)


# --- operating policies ------------------------------------------------------------------


def _policy_row(
    session: Session, tenant_id: uuid.UUID, branch_id: uuid.UUID | None
) -> OperatingPolicy | None:
    return session.scalars(
        select(OperatingPolicy).where(
            OperatingPolicy.tenant_id == tenant_id,
            _in_scope(OperatingPolicy.branch_id, branch_id),
        )
    ).one_or_none()


def effective_policy(
    session: Session, tenant_id: uuid.UUID, branch_id: uuid.UUID | None = None
) -> dict:
    values = dict(POLICY_DEFAULTS)
    scopes = [None, branch_id] if branch_id else [None]
    for scope in scopes:
        row = _policy_row(session, tenant_id, scope)
        if row:
            values |= {
                name: getattr(row, name) for name in values if getattr(row, name) is not None
            }
    return values


def policy_overrides(session: Session, tenant_id: uuid.UUID, branch_id: uuid.UUID) -> dict:
    row = _policy_row(session, tenant_id, branch_id)
    return {name: getattr(row, name) if row else None for name in BRANCH_POLICY_FIELDS}


def save_policy(
    session: Session, tenant_id: uuid.UUID, branch_id: uuid.UUID | None, values: dict
) -> None:
    _lock_gym(session, tenant_id)
    row = _policy_row(session, tenant_id, branch_id)
    if row is None:
        row = OperatingPolicy(tenant_id=tenant_id, branch_id=branch_id)
        session.add(row)
    for name, value in values.items():
        setattr(row, name, value)
    session.commit()


# --- reference data ----------------------------------------------------------------------


def seed_lookups(session: Session, tenant_id: uuid.UUID) -> None:
    """Starting values for a new gym. Does not commit."""
    session.add_all(
        LookupValue(
            tenant_id=tenant_id,
            category=category,
            code=label.lower().replace(" ", "_"),
            label=label,
            sort_order=position,
        )
        for category, labels in DEFAULT_LOOKUPS.items()
        for position, label in enumerate(labels)
    )


def list_lookups(
    session: Session,
    tenant_id: uuid.UUID,
    category: LookupCategory | None,
    include_inactive: bool,
) -> list[LookupValue]:
    query = select(LookupValue).where(LookupValue.tenant_id == tenant_id)
    if category:
        query = query.where(LookupValue.category == category)
    if not include_inactive:
        query = query.where(LookupValue.is_active)
    return list(
        session.scalars(
            query.order_by(LookupValue.category, LookupValue.sort_order, LookupValue.label)
        )
    )


def add_lookup(session: Session, value: LookupValue) -> LookupValue:
    if value.sort_order is None:
        _lock_gym(session, value.tenant_id)
        last = session.scalar(
            select(func.max(LookupValue.sort_order)).where(
                LookupValue.tenant_id == value.tenant_id, LookupValue.category == value.category
            )
        )
        value.sort_order = 0 if last is None else min(last + 1, 1000)
    try:
        with session.begin_nested():
            session.add(value)
    except IntegrityError as error:
        if "uq_lookup_values" not in (error.orig.diag.constraint_name or ""):
            raise
        raise ConflictError("That code already exists.", code="code_taken") from error
    session.commit()
    return value


def update_lookup(
    session: Session,
    tenant_id: uuid.UUID,
    category: LookupCategory,
    value_id: uuid.UUID,
    changes: dict,
) -> LookupValue:
    value = session.scalars(
        select(LookupValue).where(
            LookupValue.tenant_id == tenant_id,
            LookupValue.category == category,
            LookupValue.id == value_id,
        )
    ).one_or_none()
    if value is None:
        raise NotFoundError("Value not found.")
    for name, new in changes.items():
        setattr(value, name, new)
    session.commit()
    return value


# --- logo --------------------------------------------------------------------------------


def _image_type(data: bytes) -> str | None:
    """Decided from the content, never from what the client claims. SVG can carry scripts."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def save_logo(session: Session, tenant_id: uuid.UUID, data: bytes) -> None:
    content_type = _image_type(data)
    if content_type is None:
        raise AppError("The logo must be a PNG, JPEG or WebP image.", code="unsupported_image")
    _lock_gym(session, tenant_id)
    logo = session.get(TenantLogo, tenant_id) or TenantLogo(tenant_id=tenant_id)
    logo.content_type, logo.data = content_type, data
    session.add(logo)
    session.commit()


def get_logo(session: Session, tenant_id: uuid.UUID) -> TenantLogo:
    logo = session.get(TenantLogo, tenant_id)
    if logo is None:
        raise NotFoundError("This gym has no logo.")
    return logo


def delete_logo(session: Session, tenant_id: uuid.UUID) -> None:
    session.execute(delete(TenantLogo).where(TenantLogo.tenant_id == tenant_id))
    session.commit()
