"""FastAPI helpers for WebDAV / CalDAV verbs.

This is an L1 adapter: FastAPI / Starlette are allowed. Do not import
``meridian.db`` or SQLAlchemy. Do not register real application routes here.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypeVar

from fastapi import APIRouter, Request
from lxml import etree

from meridian.core.errors import InvalidPayloadError
from meridian.dav.errors import RequestBodyTooLarge
from meridian.dav.webdav.xml import parse_xml
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.app_settings.service import cached_snapshot

F = TypeVar("F", bound=Callable[..., Any])

DAV_METHODS = ("PROPFIND", "PROPPATCH", "REPORT", "MKCALENDAR", "MKCOL", "COPY", "MOVE")
DAV_COMPLIANCE = "1, 2, 3, calendar-access, addressbook, extended-mkcol"
WELL_KNOWN_METHODS = (
    "GET",
    "HEAD",
    "POST",
    "PUT",
    "DELETE",
    "OPTIONS",
    "PROPFIND",
    "PROPPATCH",
    "REPORT",
    "MKCALENDAR",
    "MKCOL",
    "COPY",
    "MOVE",
)


def dav_route(router: APIRouter, path: str, method: str, **kwargs: Any) -> Callable[[F], F]:
    """Decorator: router.api_route(path, methods=[method], include_in_schema=False).

    *method* is uppercase like ``PROPFIND``.
    """

    def decorator(endpoint: F) -> F:
        router.api_route(
            path,
            methods=[method],
            include_in_schema=False,
            **kwargs,
        )(endpoint)
        return endpoint

    return decorator


def _body_limit(request: Request) -> int:
    runtime = getattr(request.state, "runtime", None)
    if not isinstance(runtime, RuntimeSettings):
        runtime = cached_snapshot()
    limit = runtime.dav.max_resource_size
    if limit <= 0:
        return RuntimeSettings.defaults().dav.max_resource_size
    return limit


async def read_limited_body(request: Request, max_bytes: int) -> bytes:
    """Read the request entity, rejecting bodies larger than *max_bytes*.

    ``Content-Length`` is checked before streaming so a declared oversize
    request is not buffered. Chunked / missing-length bodies are still
    capped while reading. The bytes are cached on the request so a later
    ``body()`` / ``stream()`` (or a second call) does not see an empty entity.
    """
    cached = getattr(request, "_body", None)
    if isinstance(cached, bytes):
        if len(cached) > max_bytes:
            raise RequestBodyTooLarge(size=len(cached), limit=max_bytes)
        return cached

    declared = request.headers.get("content-length")
    if declared is not None:
        try:
            length = int(declared)
        except ValueError:
            raise InvalidPayloadError("非法 Content-Length", value=declared) from None
        if length < 0:
            raise InvalidPayloadError("非法 Content-Length", value=declared)
        if length > max_bytes:
            raise RequestBodyTooLarge(size=length, limit=max_bytes)

    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > max_bytes:
            raise RequestBodyTooLarge(size=total, limit=max_bytes)
        if chunk:
            chunks.append(chunk)
    body = b"".join(chunks)
    # 缓存供后续 ``body()`` / ``stream()`` 再读（调试中间件会先读一遍）。
    request._body = body
    return body


async def read_body(request: Request) -> bytes:
    """Read the request entity, capped by ``dav.max_resource_size``."""
    return await read_limited_body(request, _body_limit(request))


async def parse_xml_body(
    request: Request, *, max_bytes: int | None = None
) -> etree._Element | None:
    """Empty body or whitespace-only → None (PROPFIND empty = allprop).

    Otherwise parse_xml. Invalid XML → InvalidPayloadError.
    Oversized bodies → RequestBodyTooLarge (413) before parsing.
    """
    data = await read_limited_body(
        request, max_bytes if max_bytes is not None else _body_limit(request)
    )
    if not data.strip():
        return None
    return parse_xml(data)
