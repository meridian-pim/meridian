"""``GET /live`` SSE。鉴权用短会话，关 session 后再流式输出。"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from meridian.api.session import SESSION_COOKIE, load_session
from meridian.core.errors import AuthenticationError, NotFoundError
from meridian.core.live import subscribe, unsubscribe
from meridian.core.rate_limit import get_limiter
from meridian.domain.app_settings.service import AppSettingsService
from meridian.domain.users.service import UserService

router = APIRouter(tags=["live"])

_HEARTBEAT_SECONDS = 15.0


async def _authenticate(request: Request) -> tuple[int, int]:
    factory = request.app.state.session_factory
    async with factory() as session:
        runtime = await AppSettingsService().get_snapshot(session)
        token = request.cookies.get(SESSION_COOKIE)
        if not token:
            raise AuthenticationError("未登录")
        loaded = load_session(
            request.app.state.settings.app_secret,
            token,
            max_age=runtime.auth.session_max_age,
        )
        if loaded is None:
            raise AuthenticationError("未登录")
        user_id, session_epoch = loaded
        try:
            user = await UserService().get_active(session, user_id)
        except NotFoundError as exc:
            raise AuthenticationError("未登录") from exc
        if user.session_epoch != session_epoch:
            raise AuthenticationError("未登录")
        get_limiter(
            max_per_minute=runtime.auth.rate_limit_per_minute,
            max_failures=runtime.auth.login_max_attempts,
            lockout_seconds=runtime.auth.login_lockout_seconds,
        ).check(f"session|{user.id}")
        return user.id, session_epoch


async def _session_current(factory: Any, user_id: int, session_epoch: int) -> bool:
    async with factory() as session:
        try:
            user = await UserService().get_active(session, user_id)
        except NotFoundError:
            return False
        return user.session_epoch == session_epoch


async def _sse(factory: Any, user_id: int, session_epoch: int) -> AsyncIterator[str]:
    queue = subscribe(user_id)
    try:
        while True:
            try:
                message = await asyncio.wait_for(queue.get(), timeout=_HEARTBEAT_SECONDS)
            except TimeoutError:
                if not await _session_current(factory, user_id, session_epoch):
                    break
                yield ": ping\n\n"
                continue
            if not await _session_current(factory, user_id, session_epoch):
                break
            payload = {
                "kinds": list(message.kinds),
                "notifications": list(message.notifications),
            }
            yield f"data: {json.dumps(payload)}\n\n"
    finally:
        unsubscribe(user_id, queue)


@router.get("/live", summary="实时刷新")
async def live(request: Request) -> StreamingResponse:
    user_id, session_epoch = await _authenticate(request)
    expected_user = request.query_params.get("expected_user")
    if expected_user is not None and expected_user != str(user_id):
        raise AuthenticationError("会话用户已变化，请重新登录")
    return StreamingResponse(
        _sse(request.app.state.session_factory, user_id, session_epoch),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
