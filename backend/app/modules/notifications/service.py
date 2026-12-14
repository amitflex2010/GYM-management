"""Queuing and sending reminders.

A run works out what is due, records each new message once, drops what is no longer due, and sends
what is waiting. It commits before and after every send: a crash leaves a message marked as being
sent, which is reported as failed rather than sent twice.
"""

import datetime as dt
import logging
import smtplib
import uuid
from collections.abc import Callable
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.modules.identity.service import now
from app.modules.notifications import due
from app.modules.notifications.models import (
    AutomationRun,
    Kind,
    Notification,
    NotificationSettings,
    OptOut,
    Status,
)
from app.modules.tenants import service as tenants
from app.modules.tenants.models import Tenant

logger = logging.getLogger("app.notifications")

Send = Callable[[str, str, str], None]

DEFAULTS = {
    "membership_expiry": False,
    "expiry_days": [7, 1],
    "payment_due": False,
    "payment_grace_days": 3,
    "payment_repeat_days": 7,
    "class_updates": False,
}
SWITCH = {
    Kind.MEMBERSHIP_EXPIRY: "membership_expiry",
    Kind.PAYMENT_DUE: "payment_due",
    Kind.CLASS: "class_updates",
}
DUE = {
    Kind.MEMBERSHIP_EXPIRY: due.membership_expiry,
    Kind.PAYMENT_DUE: due.payment_due,
    Kind.CLASS: due.class_updates,
}
# By the gym's clock: members are not written to at night.
FIRST_HOUR, LAST_HOUR = 9, 20
RETRY_AFTER = [dt.timedelta(minutes=m) for m in (5, 15, 60, 240)]  # then it has failed
STUCK_AFTER = dt.timedelta(minutes=15)
SENDS_PER_RUN = 200


def settings_for(session: Session, tenant_id: uuid.UUID) -> NotificationSettings:
    found = session.get(NotificationSettings, tenant_id)
    return found or NotificationSettings(tenant_id=tenant_id, **DEFAULTS)


def save_settings(session: Session, tenant_id: uuid.UUID, values: dict) -> None:
    tenants.get_tenant(session, tenant_id, lock=True)
    row = session.get(NotificationSettings, tenant_id)
    if row is None:
        row = NotificationSettings(tenant_id=tenant_id)
        session.add(row)
    for name, value in values.items():
        setattr(row, name, value)
    session.commit()


def wants_reminders(session: Session, tenant_id: uuid.UUID, member_id: uuid.UUID) -> bool:
    return session.get(OptOut, (tenant_id, member_id)) is None


def set_reminders(
    session: Session, tenant_id: uuid.UUID, member_id: uuid.UUID, wanted: bool
) -> None:
    tenants.get_tenant(session, tenant_id, lock=True)
    found = session.get(OptOut, (tenant_id, member_id))
    if wanted and found:
        session.delete(found)
    elif not wanted and not found:
        session.add(OptOut(tenant_id=tenant_id, member_id=member_id))
    session.commit()


def list_notifications(
    session: Session, tenant_id: uuid.UUID, status: str | None, page: int, page_size: int
) -> tuple[list[Notification], int]:
    where = [Notification.tenant_id == tenant_id]
    if status:
        where.append(Notification.status == status)
    total = session.scalar(select(func.count()).select_from(Notification).where(*where))
    query = select(Notification).where(*where)
    query = query.order_by(Notification.created_at.desc(), Notification.id)
    rows = session.scalars(query.offset((page - 1) * page_size).limit(page_size))
    return list(rows), total


def last_runs(session: Session) -> dict[str, dt.datetime]:
    query = select(AutomationRun.kind, func.max(AutomationRun.started_at))
    return dict(session.execute(query.group_by(AutomationRun.kind)).all())


def retry(session: Session, tenant_id: uuid.UUID, notification_id: uuid.UUID) -> None:
    found = session.scalars(
        select(Notification)
        .where(Notification.tenant_id == tenant_id, Notification.id == notification_id)
        .with_for_update()
    ).one_or_none()
    if found is None:
        raise NotFoundError("Notification not found.")
    if found.status != Status.FAILED:
        raise ConflictError("Only a failed message can be retried.", code="not_failed")
    found.status, found.attempts, found.next_attempt_at = Status.PENDING, 0, now()
    session.commit()


def _permanent(error: Exception) -> bool:
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        return all(code >= 500 for code, _ in error.recipients.values())
    return False


def _queue(
    session: Session, tenant: Tenant, kind: Kind, wanted: dict[str, due.Due], run: AutomationRun
) -> None:
    current = now()
    for item in wanted.values():
        added = session.execute(
            insert(Notification)
            .values(
                id=uuid.uuid4(),
                tenant_id=tenant.id,
                member_id=item.member_id,
                kind=kind,
                dedupe_key=item.key,
                subject=item.subject,
                next_attempt_at=current,
            )
            .on_conflict_do_nothing(index_elements=["tenant_id", "dedupe_key"])
            .returning(Notification.id)
        )
        run.queued += len(added.all())
    dropped = session.execute(
        update(Notification)
        .where(
            Notification.tenant_id == tenant.id,
            Notification.kind == kind,
            Notification.status == Status.PENDING,
            Notification.dedupe_key.not_in(list(wanted)),
        )
        .values(status=Status.CANCELLED)
        .returning(Notification.id)
    )
    run.cancelled += len(dropped.all())
    session.execute(
        update(Notification)
        .where(
            Notification.tenant_id == tenant.id,
            Notification.kind == kind,
            Notification.status == Status.SENDING,
            Notification.updated_at < current - STUCK_AFTER,
        )
        .values(status=Status.FAILED, error_code="interrupted")
    )


def _claim(session: Session, tenant_id: uuid.UUID, kind: Kind) -> Notification | None:
    """Marks one waiting message as being sent. Overlapping runs take different ones."""
    found = session.scalars(
        select(Notification)
        .where(
            Notification.tenant_id == tenant_id,
            Notification.kind == kind,
            Notification.status == Status.PENDING,
            Notification.next_attempt_at <= now(),
        )
        .order_by(Notification.next_attempt_at, Notification.id)
        .limit(1)
        .with_for_update(skip_locked=True)
        .execution_options(populate_existing=True)
    ).one_or_none()
    if found:
        found.status, found.updated_at = Status.SENDING, now()
        found.attempts += 1
    session.commit()
    return found


def _deliver(session: Session, message: Notification, item: due.Due, send: Send) -> bool:
    try:
        send(item.email, item.subject, item.body)
    except Exception as error:
        # The type only: a mail server's message can repeat the address.
        message.error_code = type(error).__name__[:60]
        logger.warning("Reminder %s was not sent: %s", message.id, message.error_code)
        if _permanent(error) or message.attempts > len(RETRY_AFTER):
            message.status = Status.FAILED
        else:
            message.status = Status.PENDING
            message.next_attempt_at = now() + RETRY_AFTER[message.attempts - 1]
        session.commit()
        return False
    message.status, message.sent_at, message.error_code = Status.SENT, now(), None
    session.commit()
    return True


def run(session: Session, kind: Kind, send: Send) -> AutomationRun:
    current = now()
    record = AutomationRun(kind=kind, started_at=current, queued=0, sent=0, failed=0, cancelled=0)
    session.add(record)
    session.commit()
    switch = getattr(NotificationSettings, SWITCH[kind])
    gyms = session.scalars(
        select(NotificationSettings.tenant_id)
        .join(Tenant, Tenant.id == NotificationSettings.tenant_id)
        .where(switch, Tenant.status == "active")
    ).all()
    budget = SENDS_PER_RUN
    for tenant_id in gyms:
        tenant = session.get_one(Tenant, tenant_id)
        if not FIRST_HOUR <= current.astimezone(ZoneInfo(tenant.timezone)).hour < LAST_HOUR:
            continue
        try:
            settings = session.get_one(NotificationSettings, tenant_id)
            wanted = {d.key: d for d in DUE[kind](session, tenant, settings, current)}
            _queue(session, tenant, kind, wanted, record)
            session.commit()
            while budget and (message := _claim(session, tenant_id, kind)):
                budget -= 1
                item = wanted.get(message.dedupe_key)
                if item is None:  # put back by hand after it stopped being due
                    message.status = Status.CANCELLED
                    record.cancelled += 1
                    session.commit()
                elif _deliver(session, message, item, send):
                    record.sent += 1
                else:
                    record.failed += 1
        except Exception as error:
            # One gym's trouble must not stop the others.
            session.rollback()
            logger.error("Reminders failed for tenant %s: %s", tenant_id, type(error).__name__)
            record.failed += 1
    session.commit()
    return record
