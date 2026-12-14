"""Receiving files as raw request bodies, and deciding what they really are."""

from collections.abc import Awaitable, Callable

from fastapi import Request

from app.core.errors import AppError

IMAGE_TYPES = frozenset({"image/png", "image/jpeg", "image/webp"})
DOCUMENT_TYPES = IMAGE_TYPES | {"application/pdf"}


def sniff_type(data: bytes) -> str | None:
    """Decided from the content, never from what the client claims. SVG and HTML can run scripts."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    return None


def require_type(data: bytes, allowed: frozenset[str], message: str, code: str) -> str:
    content_type = sniff_type(data)
    if content_type not in allowed:
        raise AppError(message, code=code)
    return content_type


def limited_body(max_bytes: int, code: str) -> Callable[[Request], Awaitable[bytes]]:
    """A dependency returning the body, abandoned as soon as it exceeds the limit."""

    async def read(request: Request) -> bytes:
        data = bytearray()
        async for chunk in request.stream():
            data.extend(chunk)
            if len(data) > max_bytes:
                raise AppError(f"The file must be at most {max_bytes // 1024} KB.", code=code)
        return bytes(data)

    return read


# Uploaded files are shown or downloaded, never interpreted by the browser.
SAFE_FILE_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'",
}
