"""Public, non-sensitive information about the running API."""

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.config import Settings, get_settings
from app.core.responses import DataResponse

router = APIRouter(tags=["meta"])


class Meta(BaseModel):
    name: str
    api_version: str
    environment: str


@router.get("/meta", response_model=DataResponse[Meta])
def get_meta(settings: Annotated[Settings, Depends(get_settings)]):
    return DataResponse(
        data=Meta(name="GymFlow", api_version="v1", environment=settings.environment)
    )
