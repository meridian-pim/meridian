"""FastAPI 依赖：session、当前用户、服务工厂。

L1 适配层：不 import ``meridian.db``。session factory 挂在 ``app.state``。
"""

from __future__ import annotations

import ipaddress
import logging
import re
from collections import defaultdict
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import Annotated, Any, cast

from fastapi import Depends, Request
from fastapi.routing import APIRoute, iter_route_contexts
from starlette._utils import get_route_path

from meridian.api.csrf import assert_csrf
from meridian.api.session import SESSION_COOKIE, WIDGET_COOKIE, load_session, load_widget_cookie
from meridian.core.errors import AuthenticationError, NotFoundError, PermissionDeniedError
from meridian.core.rate_limit import get_limiter
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.app_settings.service import AppSettingsService
from meridian.domain.audit.service import AuditService
from meridian.domain.plugin_api_tokens.permissions import HOST_SCOPES
from meridian.domain.plugin_api_tokens.service import (
    PluginApiTokenService,
    VerifiedPluginApiToken,
    token_audit_user_agent,
)
from meridian.domain.plugin_settings.service import PluginSettingsService
from meridian.domain.resources.schemas import WriteMeta
from meridian.domain.resources.service import ResourceService, run_after_commit_hooks
from meridian.domain.users.service import UserService
from meridian.domain.widget_tokens.service import WidgetTokenService

logger = logging.getLogger(__name__)

Session = Any
User = Any
_PLUGIN_SCOPE_DEPENDENCY_MARKER = object()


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
        try:
            await run_after_commit_hooks(session)
        except Exception:
            logger.exception("事务已提交，但提交后钩子执行失败")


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
    session: Annotated[Session, Depends(get_session, scope="function")],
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
    """只接受 Web 会话，并校验会话写请求的 CSRF。"""
    if _has_bearer_authorization(request):
        raise AuthenticationError("此接口需要 Web 会话")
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


def _has_bearer_authorization(request: Request) -> bool:
    return any(
        value.lstrip().lower().split(maxsplit=1)[:1] == ["bearer"]
        for value in request.headers.getlist("authorization")
    )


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
    session: Annotated[Session, Depends(get_session, scope="function")],
    user: Annotated[User | None, Depends(optional_user)],
) -> User:
    """``/api/v1/widget/*`` 专用：会话可写，Bearer / widget cookie 只读。

    不接受 MCP token（``mrd_``），也不读 ``?token=``。
    """
    runtime: RuntimeSettings = request.state.runtime
    ip = client_ip(request)
    check_widget_rate_limit(runtime, ip=ip)
    if any(
        (_extract_bearer(value) or "").startswith("mra_")
        for value in request.headers.getlist("authorization")
    ):
        raise AuthenticationError("个人访问令牌不能用于 Widget")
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
            user_id, token_id, version = loaded
            verified = await tokens.authenticate_cookie(
                session, user_id=user_id, token_id=token_id, key_version=version, client_ip=ip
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


@dataclass(frozen=True, slots=True)
class PluginApiPrincipal:
    """程序化插件客户端的最小身份、时区与授权信息。"""

    user_id: int
    token_id: int
    scopes: frozenset[str]
    default_tzid: str
    locale_preference: str
    _active_check: Callable[[], Awaitable[bool]] = field(repr=False, compare=False)

    key_version: int = 1

    async def is_active(self) -> bool:
        """通过独立短 session 复查凭据；长连接应周期性调用以处理吊销和过期。"""
        return await self._active_check()


async def plugin_api_principal(
    request: Request,
    session: Annotated[Session, Depends(get_session, scope="function")],
) -> PluginApiPrincipal:
    """使用用户签发的插件 API Bearer Token 认证；不接受会话或 Widget Token。"""
    verified, user = await _verify_api_token(request, session)
    plugin_id = getattr(request.state, "plugin_id", None)
    if isinstance(plugin_id, str) and not await PluginSettingsService().is_user_enabled(
        session, plugin_id, user.id
    ):
        raise NotFoundError("插件不存在")

    async def active_check() -> bool:
        async with request.app.state.session_factory() as check_session:
            active = await PluginApiTokenService().is_active(
                check_session,
                token_id=verified.token_id,
                key_version=verified.key_version,
                user_id=user.id,
            )
            if not active or not isinstance(plugin_id, str):
                return active
            return await PluginSettingsService().is_user_enabled(check_session, plugin_id, user.id)

    return PluginApiPrincipal(
        user_id=user.id,
        token_id=verified.token_id,
        scopes=verified.scopes,
        default_tzid=user.default_tzid,
        locale_preference=user.locale_preference,
        _active_check=active_check,
        key_version=verified.key_version,
    )


async def _verify_api_token(
    request: Request,
    session: Session,
    *,
    introspection: bool = False,
    lock_organization: bool = False,
) -> tuple[VerifiedPluginApiToken, User]:
    authorizations = request.headers.getlist("authorization")
    bearer = _extract_bearer(authorizations[0]) if len(authorizations) == 1 else None
    if bearer is None:
        raise AuthenticationError("需要单独提供个人访问令牌")
    runtime = await AppSettingsService().get_snapshot(session)
    request.state.runtime = runtime
    ip = client_ip(request)
    limiter = get_limiter(
        max_per_minute=runtime.auth.rate_limit_per_minute,
        max_failures=runtime.auth.login_max_attempts,
        lockout_seconds=runtime.auth.login_lockout_seconds,
    )
    limiter.check(f"plugin-api|{ip or 'unknown'}")
    verified = await PluginApiTokenService().verify(
        session, bearer, touch=not introspection, lock_organization=lock_organization
    )
    if verified is None:
        raise AuthenticationError("个人访问令牌无效或已失效")
    limiter.check(f"plugin-api-token|{verified.token_id}")
    try:
        user = await UserService().get_active(session, verified.user_id)
    except NotFoundError as exc:
        raise AuthenticationError("个人访问令牌无效或已失效") from exc
    return verified, user


async def verify_device_pat(
    request: Request,
    session: Session,
    plugin_id: str,
    *,
    tasks: bool = False,
    catalog: bool = False,
    write: bool = False,
    record: bool = False,
) -> VerifiedPluginApiToken:
    """校验设备专用 PAT。自查和预览不写入，业务请求仍登记使用，调用方复核个人授权。"""
    if request.headers.getlist("cookie") or request.scope.get("query_string"):
        raise AuthenticationError("设备自查仅接受独立的 Bearer 令牌")
    token, _ = await _verify_api_token(
        request, session, introspection=True, lock_organization=catalog and write
    )
    permitted = f"{plugin_id}.tasks.read" in token.scopes
    if write and not catalog and f"{plugin_id}.tasks.write" not in token.scopes:
        raise PermissionDeniedError("缺少设备待办写入权限")
    objects = any(
        f"{plugin_id}.catalog.{kind}.read" in token.scopes for kind in ("projects", "tags")
    )
    if (
        (catalog and not objects)
        or (tasks and not permitted)
        or not (objects or permitted or f"{plugin_id}.timer.write" in token.scopes)
    ):
        raise PermissionDeniedError("缺少当前插件设备权限")
    if record:
        await _record_api_token_usage(
            request, session, token_id=token.token_id, user_id=token.user_id
        )
    return token


def _api_token_route_template(request: Request) -> str:
    app = request.app
    templates: dict[int, list[tuple[re.Pattern[str], str]]] | None = getattr(
        app.state, "api_token_route_templates", None
    )
    if templates is None:
        templates = defaultdict(list)
        # 延迟挂载的 APIRouter 在 scope 中保存原始路由，完整模板需读取挂载上下文。
        for context in iter_route_contexts(app.routes):
            if isinstance(context.original_route, APIRoute) and context.path_format:
                templates[id(context.original_route)].append(
                    (context.path_regex, context.path_format)
                )
        app.state.api_token_route_templates = templates
    route_path = get_route_path(request.scope)
    for pattern, template in templates.get(id(request.scope.get("route")), ()):
        if pattern.fullmatch(route_path):
            return template
    raise RuntimeError("无法解析个人访问令牌审计所需的路由模板")


async def _record_api_token_usage(
    request: Request,
    session: Session,
    *,
    token_id: int,
    user_id: int,
) -> None:
    if getattr(request.state, "api_token_usage_recorded", False):
        return
    await PluginApiTokenService().record_usage(
        session,
        token_id=token_id,
        user_id=user_id,
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
        route=f"{request.method} {_api_token_route_template(request)}",
    )
    request.state.api_token_usage_recorded = True


def rest_token_scopes(request: Request) -> frozenset[str] | None:
    """返回已通过宿主权限检查的 PAT scope；会话返回 None。"""
    return getattr(request.state, "rest_token_scopes", None)


def _assert_api_token_scopes(granted: frozenset[str], required: tuple[str, ...]) -> None:
    for scope in required:
        if scope not in granted:
            raise PermissionDeniedError("个人访问令牌缺少所需权限", scope=scope)


def assert_rest_token_scopes(request: Request, *scopes: str) -> None:
    """对宿主 PAT 检查由请求参数决定的额外权限。"""
    granted = rest_token_scopes(request)
    if granted is not None:
        _assert_api_token_scopes(granted, scopes)


def require_rest_scopes(*scopes: str) -> Any:
    """仅在显式声明的宿主 REST 路由接受 PAT，所有声明权限均须满足。"""
    if not scopes or any(scope not in HOST_SCOPES for scope in scopes):
        raise ValueError("宿主 REST 路由必须声明有效的个人访问令牌权限")

    async def _require_scopes(
        request: Request,
        session: Annotated[Session, Depends(get_session, scope="function")],
    ) -> User:
        if not _has_bearer_authorization(request):
            return await current_user(request, await optional_user(request, session))
        if SESSION_COOKIE in request.cookies or WIDGET_COOKIE in request.cookies:
            raise AuthenticationError("个人访问令牌不能与会话 Cookie 同时使用")
        verified, user = await _verify_api_token(request, session)
        _assert_api_token_scopes(verified.scopes, scopes)
        request.state.rest_token_scopes = verified.scopes
        await _record_api_token_usage(
            request, session, token_id=verified.token_id, user_id=verified.user_id
        )
        return user

    return _require_scopes


def require_plugin_scope(scope_key: str) -> Any:
    """创建要求插件局部 scope 的依赖，例如 ``sync.read``。"""
    if not scope_key or scope_key.startswith(".") or scope_key.endswith("."):
        raise ValueError("插件 API scope 键不能为空或以点号开头/结尾")

    async def _require_scope(
        request: Request,
        principal: Annotated[PluginApiPrincipal, Depends(plugin_api_principal)],
        session: Annotated[Session, Depends(get_session, scope="function")],
    ) -> PluginApiPrincipal:
        plugin_id = getattr(request.state, "plugin_id", None)
        if not isinstance(plugin_id, str):
            raise PermissionDeniedError("插件 API 路由缺少插件上下文")
        scope = f"{plugin_id}.{scope_key}"
        _assert_api_token_scopes(principal.scopes, (scope,))
        await _record_api_token_usage(
            request, session, token_id=principal.token_id, user_id=principal.user_id
        )
        return principal

    cast(Any, _require_scope).meridian_plugin_scope = (
        _PLUGIN_SCOPE_DEPENDENCY_MARKER,
        scope_key,
    )
    return _require_scope


def _registered_plugin_scope_key(dependency: object) -> str | None:
    """只识别宿主工厂创建的真实 scope guard 依赖。"""
    marker = getattr(dependency, "meridian_plugin_scope", None)
    if (
        isinstance(marker, tuple)
        and len(marker) == 2
        and marker[0] is _PLUGIN_SCOPE_DEPENDENCY_MARKER
        and isinstance(marker[1], str)
    ):
        return marker[1]
    return None


async def require_admin(
    request: Request,
    session: Annotated[Session, Depends(get_session, scope="function")],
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
    if rest_token_scopes(request) is not None:
        agent = token_audit_user_agent(agent)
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


ApiSession = Annotated[Session, Depends(get_session, scope="function")]
ApiUser = Annotated[User, Depends(current_user)]
ApiAdmin = Annotated[User, Depends(require_admin)]
ApiWidgetUser = Annotated[User, Depends(widget_user)]
ApiPluginPrincipal = Annotated[PluginApiPrincipal, Depends(plugin_api_principal)]
