"""The in-app assistant."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Request
from langchain_core.messages import messages_from_dict
from pydantic import BaseModel, StringConstraints

from app.api.deps import DbSession, require_in_any_branch
from app.api.v1.schemas import Input
from app.assistant import chat, prompt
from app.core.config import get_settings
from app.core.responses import DataResponse
from app.modules.access import service as access
from app.modules.access.permissions import Permission
from app.modules.agents import service as agents
from app.modules.assistant import service as store
from app.modules.assistant.models import Conversation

router = APIRouter(prefix="/tenants/{tenant_id}/assistant", tags=["assistant"])

Staff = Annotated[access.TenantContext, require_in_any_branch(Permission.TENANT_READ)]
Message = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class MessageIn(Input):
    conversation_id: uuid.UUID | None = None
    message: Message


class DecisionIn(Input):
    action_id: Annotated[str, StringConstraints(max_length=40)]
    approve: bool


class AboutOut(BaseModel):
    available: bool
    examples: list[str]


class SummaryOut(BaseModel):
    id: uuid.UUID
    title: str


class SaidOut(BaseModel):
    role: str  # user or assistant
    text: str


class PendingOut(BaseModel):
    action_id: str
    summary: str


class ConversationOut(SummaryOut):
    messages: list[SaidOut]
    pending: PendingOut | None


def _out(db: DbSession, conversation: Conversation) -> DataResponse[ConversationOut]:
    said = []
    stored = [r.data for r in store.messages(db, conversation.id)]
    for message in messages_from_dict(stored):
        # Tool traffic stays out of sight; only what was said is shown.
        if (
            message.type in ("human", "ai")
            and message.text
            and not getattr(message, "tool_calls", None)
        ):
            role = "user" if message.type == "human" else "assistant"
            said.append(SaidOut(role=role, text=str(message.text)))
    waiting = conversation.pending
    return DataResponse(
        data=ConversationOut(
            id=conversation.id,
            title=conversation.title,
            messages=said,
            pending=PendingOut(action_id=waiting["id"], summary=waiting["summary"])
            if waiting
            else None,
        )
    )


@router.get("", response_model=DataResponse[AboutOut])
def about(context: Staff, request: Request):
    agents.require_staff(context)
    names = prompt.offered(context)
    key = get_settings().openai_api_key.get_secret_value()
    return DataResponse(
        data=AboutOut(
            available=bool(key) or request.app.state.chat_model is not chat.openai_model,
            examples=[text for tool, text in prompt.EXAMPLES if tool in names],
        )
    )


@router.get("/conversations", response_model=DataResponse[list[SummaryOut]])
def list_conversations(context: Staff, db: DbSession):
    agents.require_staff(context)
    found = store.list_own(db, context)
    return DataResponse(data=[SummaryOut(id=c.id, title=c.title) for c in found])


@router.get("/conversations/{conversation_id}", response_model=DataResponse[ConversationOut])
def get_conversation(conversation_id: uuid.UUID, context: Staff, db: DbSession):
    agents.require_staff(context)
    return _out(db, store.get(db, context, conversation_id))


@router.post("/messages", response_model=DataResponse[ConversationOut])
def send_message(body: MessageIn, context: Staff, db: DbSession, request: Request):
    state = request.app.state
    conversation = chat.send(
        db, context, state.mcp_server, state.chat_model, body.conversation_id, body.message
    )
    return _out(db, conversation)


@router.post(
    "/conversations/{conversation_id}/decision", response_model=DataResponse[ConversationOut]
)
def decide(
    conversation_id: uuid.UUID,
    body: DecisionIn,
    context: Staff,
    db: DbSession,
    request: Request,
):
    conversation = chat.decide(
        db,
        context,
        request.app.state.mcp_server,
        conversation_id,
        body.action_id,
        body.approve,
    )
    return _out(db, conversation)


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: uuid.UUID, context: Staff, db: DbSession) -> None:
    agents.require_staff(context)
    store.remove(db, context, conversation_id)
