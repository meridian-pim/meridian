"""FastAPI 依赖：session、当前用户、服务工厂。

L1 适配层：不 import ``meridian.db``。session factory 挂在 ``app.state``。
"""

from __future__ import annotations

import ipaddress
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import Depends, Request

from meridian.api.csrf import assert_csrf
from meridian.api.session import SESSION_COOKIE, WIDGET_COOKIE, load_session, load_widget_cookie
from meridian.core.errors import AuthenticationError, NotFoundError, PermissionDeniedError
from meridian.core.rate_limit import get_limiter
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.app_settings.service import AppSettingsService
from meridian.domain.audit.service import AuditService
from meridian.domain.resources.schemas import WriteMeta
from meridian.domain.resources.service import ResourceService, run_after_commit_hooks
from meridian.domain.users.service import UserService
from meridian.domain.widget_tokens.service import WidgetTokenService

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
    expected_user = request.headers.get("X-Meridian-Expected-User")
    if expected_user is None and request.url.path.endswith("/photo"):
        expected_user = request.query_params.get("_meridian_user")
    if expected_user is not None and expected_user != str(user.id):
        raise AuthenticationError("会话用户已变化，请重新登录")
    runtime: RuntimeSettings = request.state.runtime
    limiter = get_limiter(
        max_per_minute=runtime.auth.rate_limit_per_minute,
        max_failures=runtime.auth.login_max_attempts,
        lockout_seconds=runtime.auth.login_lockout_seconds,
    )
    limiter.check(f"session|{user.id}")
    assert_csrf(request)
    return user


def _extract_bearer(authorization: str | None) -> str | None:
    if authorization is None:
        return None
    scheme, _, remainder = authorization.partition(" ")
    if scheme.lower() != "bearer" or not remainder.strip():
        return None
    return remainder.strip()


def widget_rate_limiter(runtime: RuntimeSettings) -> Any:
    return get_limiter(
        max_per_minute=runtime.widget.rate_limit_per_minute,
        max_failures=runtime.auth.login_max_attempts,
        lockout_seconds=runtime.auth.login_lockout_seconds,
    )


def check_widget_rate_limit(
    runtime: RuntimeSettings,
    *,
    ip: str | None,
    token_id: int | None = None,
    ip_already_checked: bool = False,
) -> None:
    limiter = widget_rate_limiter(runtime)
    if not ip_already_checked:
        limiter.check(f"widget|{ip or 'unknown'}")
    if token_id is not None:
        limiter.check(f"widget-token|{token_id}")


async def widget_user(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    user: Annotated[User | None, Depends(optional_user)],
) -> User:
    """``/api/v1/widget/*`` 专用：会话可写，Bearer / widget cookie 只读。

    不接受 MCP token（``mrd_``），也不读 ``?token=``。
    """
    runtime: RuntimeSettings = request.state.runtime
    ip = client_ip(request)
    check_widget_rate_limit(runtime, ip=ip)
    if user is not None:
        request.state.widget_writable = True
        return user

    tokens = WidgetTokenService()
    bearer = _extract_bearer(request.headers.get("authorization"))
    if bearer is not None:
        verified = await tokens.verify(session, bearer, client_ip=ip)
        if verified is None:
            raise AuthenticationError("未登录")
        check_widget_rate_limit(runtime, ip=ip, token_id=verified.token_id, ip_already_checked=True)
        try:
            token_user = await UserService().get_active(session, verified.user_id)
        except NotFoundError as exc:
            raise AuthenticationError("未登录") from exc
        request.state.widget_writable = False
        return token_user

    cookie = request.cookies.get(WIDGET_COOKIE)
    if cookie:
        settings = request.app.state.settings
        loaded = load_widget_cookie(
            settings.app_secret, cookie, max_age=runtime.widget.session_max_age
        )
        if loaded is not None:
            user_id, token_id = loaded
            verified = await tokens.authenticate_cookie(
                session, user_id=user_id, token_id=token_id, client_ip=ip
            )
            if verified is not None:
                check_widget_rate_limit(
                    runtime, ip=ip, token_id=verified.token_id, ip_already_checked=True
                )
                try:
                    cookie_user = await UserService().get_active(session, verified.user_id)
                except NotFoundError as exc:
                    raise AuthenticationError("未登录") from exc
                request.state.widget_writable = False
                return cookie_user

    raise AuthenticationError("未登录")


async def require_admin(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    user: Annotated[User, Depends(current_user)],
) -> User:
    """要求当前用户为管理员。

    叠在 ``current_user`` 上，因此 CSRF 与会话限流仍然生效。
    未登录 → ``AuthenticationError``（401）；已登录但非管理员 →
    ``PermissionDeniedError``（403），避免前端把 403 当成掉登录。
    """
    if user.is_admin:
        return user
    await AuditService().record(
        session,
        action="admin.denied",
        actor_type="user",
        user_id=user.id,
        source="rest",
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
        detail={"path": request.url.path},
    )
    # get_session 在领域异常时 rollback；拒绝审计必须落库，所以先 commit。
    await session.commit()
    raise PermissionDeniedError("需要管理员权限")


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
ApiAdmin = Annotated[User, Depends(require_admin)]
ApiWidgetUser = Annotated[User, Depends(widget_user)]
