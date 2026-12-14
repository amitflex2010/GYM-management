"""One exchange with the assistant: build the context, run the workflow, keep the history."""

import logging
import uuid
from collections.abc import Callable
from functools import partial
from typing import Any

import anyio
from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    HumanMessage,
    message_to_dict,
    messages_from_dict,
)
from mcp.server.mcpserver import MCPServer
from sqlalchemy.orm import Session

from app.assistant import agent, prompt
from app.core.config import get_settings
from app.core.errors import AppError
from app.mcp_server.server import acting
from app.modules.access import service as access
from app.modules.agents import service as agents
from app.modules.assistant import service as store
from app.modules.identity.models import User, UserStatus
from app.modules.members import service as members
from app.modules.tenants import service as tenants

logger = logging.getLogger("app.assistant")

REMEMBERED_QUESTIONS = 8

ModelFactory = Callable[[], Any]


class AssistantUnavailable(AppError):
    status_code = 503
    code = "assistant_unavailable"


def openai_model():
    """None until a key is configured."""
    settings = get_settings()
    key = settings.openai_api_key.get_secret_value()
    if not key:
        return None
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(model=settings.assistant_model, api_key=key, timeout=45, max_retries=1)


def _caller(user_id: uuid.UUID, tenant_id: uuid.UUID) -> Callable[[Session], Any]:
    """Looked up again at every tool call, so a removed role takes effect mid-conversation."""

    def resolve(db: Session) -> agents.Caller | None:
        user = db.get(User, user_id)
        if user is None or user.status != UserStatus.ACTIVE:
            return None
        context = access.resolve_context(db, user, tenant_id)
        agents.require_staff(context)
        return agents.Caller(None, True, context)

    return resolve


def _run(context: access.TenantContext, work: Callable) -> Any:
    token = acting.set(_caller(context.user.id, context.tenant.id))
    try:
        return anyio.run(work)
    finally:
        acting.reset(token)


def _recent(history: list[AnyMessage]) -> list[AnyMessage]:
    """The last few questions and what followed; never cut inside a tool exchange."""
    starts = [i for i, m in enumerate(history) if isinstance(m, HumanMessage)]
    if len(starts) <= REMEMBERED_QUESTIONS:
        return history
    return history[starts[-REMEMBERED_QUESTIONS] :]


def _stored(message: AnyMessage) -> tuple[str, dict]:
    return message.type, message_to_dict(message)


def send(
    db: Session,
    context: access.TenantContext,
    server: MCPServer,
    model_factory: ModelFactory,
    conversation_id: uuid.UUID | None,
    text: str,
):
    """Answers a message. A change waiting for confirmation is dropped by moving on."""
    agents.require_staff(context)
    history: list[AnyMessage] = []
    after = 0
    if conversation_id:
        store.get(db, context, conversation_id)
        rows = store.messages(db, conversation_id)
        history = messages_from_dict([r.data for r in rows])
        after = rows[-1].position if rows else 0
    store.check_rate(db, context)
    model = model_factory()
    if model is None:
        raise AssistantUnavailable(
            "The assistant is not set up on this server.", code="assistant_not_configured"
        )
    scope = None
    if not any(g.branch_id is None for g in context.grants):
        scope = {g.branch_id for g in context.grants}
    branches = [
        (str(b.id), b.name)
        for b in tenants.list_branches(db, context.tenant.id, scope)
        if b.status == "active"
    ]
    today = members.today(context.tenant)
    system = prompt.system_prompt(context, f"{today:%A} {today}", branches)
    names = prompt.offered(context)
    question = HumanMessage(text)
    db.commit()  # hold no transaction while waiting for the model

    try:
        turn = _run(
            context,
            partial(agent.run_turn, server, model, names, system, [*_recent(history), question]),
        )
    except Exception as error:
        # The type only: the message of a provider error can echo the conversation or the key.
        logger.error("Assistant turn failed: %s", _describe(error))
        raise AssistantUnavailable(
            "The assistant is not available right now. Nothing was changed."
        ) from None
    return store.save_turn(
        db,
        context,
        conversation_id,
        title=text,
        after=after,
        new=[_stored(m) for m in (question, *turn.messages)],
        pending=turn.pending,
    )


def _describe(error: BaseException) -> str:
    if isinstance(error, BaseExceptionGroup):
        return ", ".join(_describe(e) for e in error.exceptions)
    return type(error).__name__


def decide(
    db: Session,
    context: access.TenantContext,
    server: MCPServer,
    conversation_id: uuid.UUID,
    action_id: str,
    approve: bool,
):
    """The person's answer to a proposed change. The model has no part in this."""
    agents.require_staff(context)
    pending = store.take_pending(db, context, conversation_id, action_id)
    if approve:
        said = _run(context, partial(agent.carry_out, server, pending))
    else:
        said = "Cancelled. Nothing was changed."
    rows = store.messages(db, conversation_id)
    return store.save_turn(
        db,
        context,
        conversation_id,
        title="",
        after=rows[-1].position,
        new=[_stored(AIMessage(said))],
        pending=None,
    )
