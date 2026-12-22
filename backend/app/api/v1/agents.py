"""Access tokens for AI agents, and the record of what they did."""

import uuid
from typing import Annotated

from fastapi import APIRouter

from app.api.deps import DbSession, PageNumber, PageSize, require_in_any_branch
from app.api.v1.agent_schemas import NewTokenOut, TokenIn, TokenOut, ToolCallOut
from app.core.responses import DataResponse, PageMeta, PageResponse
from app.modules.access import service as access
from app.modules.access.permissions import Permission
from app.modules.agents import service as agents
from app.modules.identity.service import now

router = APIRouter(prefix="/tenants/{tenant_id}", tags=["ai access"])

# The service limits this to staff with AI access on, and to their own tokens
# unless they manage users.
Staff = Annotated[access.TenantContext, require_in_any_branch(Permission.TENANT_READ)]


def _fields(token, owner_name: str) -> dict:
    state = "active"
    if token.revoked_at:
        state = "revoked"
    elif token.expires_at <= now():
        state = "expired"
    return {
        "id": token.id,
        "name": token.name,
        "owner_name": owner_name,
        "allow_writes": token.allow_writes,
        "issued_at": token.issued_at,
        "expires_at": token.expires_at,
        "last_used_at": token.last_used_at,
        "state": state,
    }


@router.get("/agent-tokens", response_model=DataResponse[list[TokenOut]])
def list_tokens(context: Staff, db: DbSession):
    agents.require_ai_access(context)
    found = agents.list_tokens(db, context)
    return DataResponse(data=[TokenOut(**_fields(t, o.full_name)) for t, o in found])


@router.post("/agent-tokens", status_code=201, response_model=DataResponse[NewTokenOut])
def create_token(body: TokenIn, context: Staff, db: DbSession):
    token, secret = agents.create_token(db, context, **body.model_dump())
    fields = _fields(token, context.membership.full_name)
    return DataResponse(data=NewTokenOut(**fields, token=secret))


@router.post("/agent-tokens/{token_id}/revoke", response_model=DataResponse[list[TokenOut]])
def revoke_token(token_id: uuid.UUID, context: Staff, db: DbSession):
    agents.require_ai_access(context)
    agents.revoke_token(db, context, token_id)
    return list_tokens(context, db)


@router.get("/agent-tool-calls", response_model=PageResponse[ToolCallOut])
def list_calls(context: Staff, db: DbSession, page: PageNumber = 1, page_size: PageSize = 20):
    agents.require_ai_access(context)
    rows, total = agents.calls(db, context, page, page_size)
    data = [
        ToolCallOut(
            occurred_at=r.occurred_at,
            actor_name=r.actor_name,
            assistant=r.token_id is None,
            tool=r.tool,
            outcome=r.outcome,
            error_code=r.error_code,
        )
        for r in rows
    ]
    return PageResponse(data=data, meta=PageMeta(page=page, page_size=page_size, total=total))
