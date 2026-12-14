"""Version 1 of the REST API. Module routers are included here."""

from fastapi import APIRouter

from app.api.v1 import meta

router = APIRouter(prefix="/api/v1")
router.include_router(meta.router)
