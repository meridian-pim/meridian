"""DAV request logging middleware (not registered here)."""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable

from starlette.requests import Request
from starlette.responses import Response

from meridian.core.logging import get_logger

log = get_logger("meridian.dav")

_DEBUG_BODY_LIMIT = 4096


async def dav_logging_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Log method, path, Depth, User-Agent, status, and duration_ms.

    Reads ``request.app.state.settings`` when present. If
    ``settings.dav_debug_log`` is true, also logs a truncated body at debug.
    """
    started = time.perf_counter()
    settings = _settings(request)
    debug = bool(getattr(settings, "dav_debug_log", False))
    body_preview: str | None = None
    body_truncated = False
    if debug:
        raw = await request.body()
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


def _settings(request: Request) -> object | None:
    try:
        return getattr(request.app.state, "settings", None)
    except (AttributeError, KeyError):
        return None
