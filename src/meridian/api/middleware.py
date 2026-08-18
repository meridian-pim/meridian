"""REST 请求限流中间件。"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from fastapi import Request, Response

from meridian.api.deps import client_ip
from meridian.core.rate_limit import get_limiter
from meridian.domain.app_settings.service import load_live_snapshot


async def rest_rate_limit_middleware(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    """对 ``/api/v1`` 按客户端 IP 做滑动窗口限流。DAV 路径不走这里。"""
    if not request.url.path.startswith("/api/v1"):
        return await call_next(request)
    snapshot = await load_live_snapshot(getattr(request.app.state, "session_factory", None))
    limiter = get_limiter(
        max_per_minute=snapshot.auth.rate_limit_per_minute,
        max_failures=snapshot.auth.login_max_attempts,
        lockout_seconds=snapshot.auth.login_lockout_seconds,
    )
    limiter.check(f"rest|{client_ip(request) or 'unknown'}")
    return await call_next(request)
