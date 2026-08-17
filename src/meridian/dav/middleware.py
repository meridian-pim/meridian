"""DAV request logging middleware (not registered here)."""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable

from starlette.requests import Request
from starlette.responses import Response

from meridian.core.errors import InvalidPayloadError
from meridian.core.logging import get_logger
from meridian.dav.errors import RequestBodyTooLarge, exception_to_response
from meridian.dav.methods import _body_limit, read_limited_body
from meridian.domain.app_settings.service import load_live_snapshot

log = get_logger("meridian.dav")

_DEBUG_BODY_LIMIT = 4096


async def dav_logging_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Log method, path, Depth, User-Agent, status, and duration_ms.

    Reads ``dav.debug_log`` via ``load_live_snapshot``. If true, also logs a
    truncated body at debug, still capped by ``dav.max_resource_size``.
    Middleware runs before a route-scoped DB session exists.
    """
    started = time.perf_counter()
    factory = getattr(request.app.state, "session_factory", None)
    debug = (await load_live_snapshot(factory)).dav.debug_log
    body_preview: str | None = None
    body_truncated = False
    if debug:
        try:
            raw = await read_limited_body(request, _body_limit(request))
        except (RequestBodyTooLarge, InvalidPayloadError) as exc:
            return exception_to_response(exc)
        body_truncated = len(raw) > _DEBUG_BODY_LIMIT
        body_preview = raw[:_DEBUG_BODY_LIMIT].decode("utf-8", errors="replace")
    response = await call_next(request)
    duration_ms = round((time.perf_counter() - started) * 1000, 1)
    log.info(
        "meridian.dav.request",
        method=request.method,
        path=request.url.path,
        depth=request.headers.get("depth"),
        user_agent=request.headers.get("user-agent"),
        status=response.status_code,
        duration_ms=duration_ms,
    )
    if body_preview is not None:
        log.debug(
            "meridian.dav.request_body",
            body=body_preview,
            body_truncated=body_truncated,
        )
    return response
