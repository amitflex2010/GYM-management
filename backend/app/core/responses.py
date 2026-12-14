"""Success envelopes for /api/v1. Errors are defined in app.core.errors."""

from pydantic import BaseModel


class DataResponse[T](BaseModel):
    data: T


class PageMeta(BaseModel):
    page: int
    page_size: int
    total: int


class PageResponse[T](BaseModel):
    data: list[T]
    meta: PageMeta
