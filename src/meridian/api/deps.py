"""FastAPI 依赖：session、当前用户、服务工厂。

L1 适配层：不 import ``meridian.db``。session factory 挂在 ``app.state``。
"""

from __future__ import annotations

import ipaddress
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import Depends, Request

from meridian.api.csrf import assert_csrf
from meridian.api.session import SESSION_COOKIE, load_session
from meridian.core.errors import AuthenticationError, NotFoundError
from meridian.core.rate_limit import get_limiter
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.app_settings.service import AppSettingsService
from meridian.domain.resources.schemas import WriteMeta
from meridian.domain.resources.service import ResourceService, run_after_commit_hooks
from meridian.domain.users.service import UserService

Session = Any
User = Any


async def get_session(request: Request) -> AsyncIterator[Session]:
    """一个 HTTP 请求 = 一个 session = 一个事务。成功则 commit，然后跑 after-commit hook。"""
    factory = request.app.state.session_factory
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        await run_after_commit_hooks(session)


def client_ip(request: Request) -> str | None:
    host = request.client.host if request.client is not None else None
    if host is None:
        return None
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return None
    return host


async def optional_user(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> User | None:
    runtime = await AppSettingsService().get_snapshot(session)
    request.state.runtime = runtime
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    settings = request.app.state.settings
    loaded = load_session(settings.app_secret, token, max_age=runtime.auth.session_max_age)
    if loaded is None:
        return None
    user_id, session_epoch = loaded
    try:
        user = await UserService().get_active(session, user_id)
    except NotFoundError:
        return None
    if user.session_epoch != session_epoch:
        return None
    return user


async def current_user(
    request: Request,
    user: Annotated[User | None, Depends(optional_user)],
) -> User:
    if user is None:
        raise AuthenticationError("未登录")
    runtime: RuntimeSettings = request.state.runtime
    limiter = get_limiter(
        max_per_minute=runtime.auth.rate_limit_per_minute,
        max_failures=runtime.auth.login_max_attempts,
        lockout_seconds=runtime.auth.login_lockout_seconds,
    )
    limiter.check(f"session|{user.id}")
    assert_csrf(request)
    return user


def rest_write_meta(request: Request, user: User, *, source: str = "rest") -> WriteMeta:
    agent = request.headers.get("user-agent")
    return WriteMeta(
        actor_type="user",
        actor_id=user.id,
        source=source,
        client_info=agent[:512] if agent else None,
        if_match=request.headers.get("if-match"),
    )


def resource_service(request: Request) -> ResourceService:
    runtime: RuntimeSettings = request.state.runtime
    return ResourceService(runtime)


ApiSession = Annotated[Session, Depends(get_session)]
ApiUser = Annotated[User, Depends(current_user)]
