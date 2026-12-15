"""Application factory."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.orm import Session
from starlette.routing import Route

from app.api import health, v1
from app.assistant.chat import openai_model
from app.core.config import get_settings
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.db.session import get_engine
from app.mcp_server.server import build as build_mcp


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)

    hosts = [h.strip() for h in settings.mcp_allowed_hosts.split(",") if h.strip()]
    mcp_server, mcp_app = build_mcp(lambda: app.state.session_factory(), hosts)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        async with mcp_server.session_manager.run():
            yield

    docs_enabled = settings.environment != "production"
    app = FastAPI(
        title="GymFlow API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs" if docs_enabled else None,
        redoc_url=None,
        openapi_url="/openapi.json" if docs_enabled else None,
    )
    app.add_middleware(RequestContextMiddleware, hsts=settings.environment == "production")
    register_error_handlers(app)
    app.include_router(health.router)
    app.include_router(v1.router)
    app.state.session_factory = lambda: Session(get_engine())
    app.state.mcp_server = mcp_server
    app.state.chat_model = openai_model
    app.router.routes.append(Route("/mcp", endpoint=mcp_app))
    return app


app = create_app()
