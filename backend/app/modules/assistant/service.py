"""Storing conversations. Every read is limited to the person's own."""

import datetime as dt
import uuid

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.modules.access.service import TenantContext
from app.modules.assistant.models import Conversation, ConversationMessage
from app.modules.identity.service import now

MESSAGES_PER_MINUTE = 10
LISTED = 30


def _own(context: TenantContext):
    return (
        Conversation.tenant_id == context.tenant.id,
        Conversation.membership_id == context.membership.id,
    )


def get(
    session: Session, context: TenantContext, conversation_id: uuid.UUID, *, lock: bool = False
) -> Conversation:
    query = select(Conversation).where(*_own(context), Conversation.id == conversation_id)
    if lock:
        query = query.with_for_update()
    found = session.scalars(query.execution_options(populate_existing=True)).one_or_none()
    if found is None:
        raise NotFoundError("Conversation not found.")
    return found


def list_own(session: Session, context: TenantContext) -> list[Conversation]:
    query = select(Conversation).where(*_own(context))
    return list(session.scalars(query.order_by(Conversation.updated_at.desc()).limit(LISTED)))


def messages(session: Session, conversation_id: uuid.UUID) -> list[ConversationMessage]:
    query = select(ConversationMessage).where(
        ConversationMessage.conversation_id == conversation_id
    )
    return list(session.scalars(query.order_by(ConversationMessage.position)))


def check_rate(session: Session, context: TenantContext) -> None:
    recent = session.scalar(
        select(func.count())
        .select_from(ConversationMessage)
        .join(Conversation, Conversation.id == ConversationMessage.conversation_id)
        .where(
            *_own(context),
            ConversationMessage.kind == "human",
            ConversationMessage.created_at > now() - dt.timedelta(minutes=1),
        )
    )
    if recent >= MESSAGES_PER_MINUTE:
        raise ConflictError("Too many messages. Wait a minute.", code="rate_limited")


def save_turn(
    session: Session,
    context: TenantContext,
    conversation_id: uuid.UUID | None,
    *,
    title: str,
    after: int,
    new: list[tuple[str, dict]],
    pending: dict | None,
) -> Conversation:
    """Appends messages (kind, data) after position `after`, which must still be the last."""
    if conversation_id:
        conversation = get(session, context, conversation_id, lock=True)
    else:
        conversation = Conversation(
            id=uuid.uuid4(),
            tenant_id=context.tenant.id,
            membership_id=context.membership.id,
            title=title[:80],
        )
        session.add(conversation)
        session.flush()
    conversation.pending = pending
    conversation.updated_at = now()
    session.add_all(
        ConversationMessage(
            tenant_id=context.tenant.id,
            conversation_id=conversation.id,
            position=after + number,
            kind=kind,
            data=data,
            created_at=now(),
        )
        for number, (kind, data) in enumerate(new, start=1)
    )
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise ConflictError(
            "This conversation changed while you were waiting. Send that again.",
            code="conversation_changed",
        ) from error
    return conversation


def take_pending(
    session: Session, context: TenantContext, conversation_id: uuid.UUID, action_id: str
) -> dict:
    """Removes the waiting change and returns it, so that it can be acted on only once."""
    conversation = get(session, context, conversation_id, lock=True)
    pending = conversation.pending
    if not pending or pending["id"] != action_id:
        session.rollback()
        raise ConflictError("Nothing is waiting for confirmation.", code="nothing_pending")
    conversation.pending = None
    session.commit()
    return pending


def remove(session: Session, context: TenantContext, conversation_id: uuid.UUID) -> None:
    conversation = get(session, context, conversation_id, lock=True)
    session.execute(delete(Conversation).where(Conversation.id == conversation.id))
    session.commit()
