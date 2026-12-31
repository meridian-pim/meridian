"""REST 会话认证：登录密码签发 cookie，与 DAV 应用密码分离。

``/me`` 写接口挂在本路由上（去掉 ``/auth`` 前缀后的显式路径），因为
``api/v1/__init__.py`` 只 include 已有 router，不宜再加独立 ``me`` 模块。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any

from fastapi import APIRouter, Path, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import select

from meridian.api.csrf import new_csrf_token, valid_csrf_token
from meridian.api.deps import ApiSession, ApiUser, client_ip
from meridian.api.pagination import clamp_limit, decode_cursor, encode_cursor
from meridian.api.schemas.auth import (
    AuthSessionOut,
    ChangePasswordIn,
    LoginIn,
    McpScopesIn,
    MeUpdateIn,
    MyCredentialCreateIn,
    MyCredentialPatchIn,
    MyDavCredentialCreatedOut,
    MyDavCredentialOut,
    MyMcpTokenCreatedOut,
    MyMcpTokenCreateIn,
    MyMcpTokenOut,
    MyPluginApiPermissionOut,
    MyPluginApiPermissionsOut,
    MyPluginApiTokenCreatedOut,
    MyPluginApiTokenCreateIn,
    MyPluginApiTokenOut,
    MyPluginApiTokenUsageListOut,
    MyPluginApiTokenUsageOut,
    MyWidgetTokenCreatedOut,
    MyWidgetTokenCreateIn,
    MyWidgetTokenOut,
    UserOut,
)
from meridian.api.schemas.common import COMMON_ERROR_RESPONSES, PageOut
from meridian.api.session import (
    CSRF_COOKIE,
    clear_auth_cookies,
    dump_session,
    set_csrf_cookie,
    set_session_cookie,
)
from meridian.core.errors import AuthenticationError, InvalidPayloadError
from meridian.core.rate_limit import get_limiter
from meridian.db.models.mcp_token import McpToken
from meridian.db.models.plugin_api_token import PluginApiToken
from meridian.db.models.user import DavCredential, User
from meridian.db.models.widget_token import WidgetToken
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.app_settings.service import AppSettingsService
from meridian.domain.audit.service import AuditService
from meridian.domain.mcp_tokens.access import LEGACY, plugin_scopes, validate_scopes
from meridian.domain.mcp_tokens.schemas import encode_crockford, mcp_token_prefix
from meridian.domain.mcp_tokens.service import McpTokenService
from meridian.domain.plugin_api_tokens.permissions import HOST_SCOPES
from meridian.domain.plugin_api_tokens.service import (
    MAX_TOKEN_ID,
    IssuedPluginApiToken,
    PluginApiTokenService,
    plugin_api_token_prefix,
    token_audit_user_agent,
    user_plugin_api_permissions,
)
from meridian.domain.users.service import UNSET, UserService, lock_personal_credential
from meridian.domain.widget_tokens.schemas import widget_token_prefix
from meridian.domain.widget_tokens.service import WidgetTokenService

router = APIRouter(tags=["auth"])
_auth = APIRouter(prefix="/auth")
PluginApiTokenId = Annotated[int, Path(ge=1, le=MAX_TOKEN_ID)]


def user_out(user: Any) -> UserOut:
    return UserOut(
        id=user.id,
        username=user.username,
        display_name=user.display_name,
        email=user.email,
        is_admin=user.is_admin,
        default_tzid=user.default_tzid,
        week_start=user.week_start,
        calendar_overlap_mode=user.calendar_overlap_mode,
        locale_preference=user.locale_preference,
        time_reminder_lead_minutes=user.time_reminder_lead_minutes,
        sync_settings=getattr(user, "sync_settings", None) or {},
    )


def _limiter(runtime: RuntimeSettings) -> Any:
    return get_limiter(
        max_per_minute=runtime.auth.rate_limit_per_minute,
        max_failures=runtime.auth.login_max_attempts,
        lockout_seconds=runtime.auth.login_lockout_seconds,
    )


def set_auth_cookies(
    response: Response,
    request: Request,
    *,
    user_id: int,
    session_epoch: int,
    csrf_token: str,
    runtime: RuntimeSettings,
) -> None:
    secret = request.app.state.settings.app_secret
    max_age = runtime.auth.session_max_age
    require_https = runtime.security.require_https
    set_session_cookie(
        response,
        request,
        dump_session(secret, user_id, session_epoch=session_epoch),
        max_age=max_age,
        require_https=require_https,
    )
    set_csrf_cookie(
        response,
        request,
        csrf_token,
        max_age=max_age,
        require_https=require_https,
    )


def emit_auth_session(
    request: Request,
    response: Response,
    user: Any,
    runtime: RuntimeSettings,
) -> AuthSessionOut:
    existing_token = request.cookies.get(CSRF_COOKIE)
    csrf_token = (
        existing_token
        if existing_token is not None and valid_csrf_token(existing_token)
        else new_csrf_token()
    )
    set_auth_cookies(
        response,
        request,
        user_id=user.id,
        session_epoch=user.session_epoch,
        csrf_token=csrf_token,
        runtime=runtime,
    )
    return AuthSessionOut(user=user_out(user), csrf_token=csrf_token)


def _credential_cursor_id(cursor: str | None) -> int | None:
    payload = decode_cursor(cursor)
    if payload is None:
        return None
    value = payload.get("id")
    if not isinstance(value, int) or value < 1:
        raise InvalidPayloadError("非法凭据 cursor")
    return value


async def _expected_key(request: Request, session: ApiSession, user: ApiUser) -> int:
    # 排队期间若注销或修改过登录密码，禁止用旧网页确认改动凭据。
    if (
        await session.scalar(
            select(User.session_epoch).where(User.id == user.id).with_for_update(read=True)
        )
        != user.session_epoch
    ):
        raise AuthenticationError("登录已失效")
    # 旧网页未传版本时只允许处理从未原位轮换的第一版。不能隐式取当前版本。
    values = request.headers.getlist("if-match")
    if not values:
        return 1
    if len(values) == 1:
        version = values[0][1:-1]
        if (
            values[0] == f'"{version}"'
            and version.isascii()
            and version.isdecimal()
            and len(version) <= 10
        ):
            return int(version)
    raise InvalidPayloadError("请重新核对凭据版本")


async def _audit_rotation(
    request: Request, session: ApiSession, user_id: int, kind: str, row_id: int, version: int
) -> None:
    await AuditService().record(
        session,
        action=kind + "s.rotate",
        actor_type="user",
        user_id=user_id,
        source="rest",
        ip=client_ip(request),
        target_type=kind,
        target_id=row_id,
        detail={"key_version": version},
    )


def _dav_display_id(credential_id: int) -> str:
    """生成不含 DAV 密码片段的短凭据标识。"""
    return f"dav_{encode_crockford(credential_id)}"


def _credential_page[T](
    rows: list[T], limit: int, get_id: Callable[[T], int]
) -> tuple[list[T], str | None]:
    page = rows[:limit]
    if len(rows) <= limit or not page:
        return page, None
    return page, encode_cursor({"id": get_id(page[-1])})


@_auth.post(
    "/login",
    summary="登录并签发会话 cookie",
    response_model=AuthSessionOut,
    responses={
        401: {
            **COMMON_ERROR_RESPONSES[401],
            "description": "用户名或密码错误",
        },
        429: {
            **COMMON_ERROR_RESPONSES[429],
            "description": "登录失败过多或请求过频",
        },
    },
)
async def login(
    body: LoginIn,
    request: Request,
    response: Response,
    session: ApiSession,
) -> AuthSessionOut | JSONResponse:
    runtime = await AppSettingsService().get_snapshot(session)
    request.state.runtime = runtime
    ip = client_ip(request) or "unknown"
    user_agent = request.headers.get("user-agent")
    key = f"{body.username.lower()}|{ip}"
    limiter = _limiter(runtime)
    limiter.check(key)
    user = await UserService().authenticate_password(
        session, username=body.username, password=body.password
    )
    audit = AuditService()
    if user is None:
        limiter.record_failure(key)
        await audit.record(
            session,
            action="login.failed",
            actor_type="user",
            source="rest",
            ip=client_ip(request),
            user_agent=user_agent,
            detail={"username": body.username.lower()},
        )
        # 返回响应而不是抛异常，让 get_session 能提交 audit_log。
        return JSONResponse(
            status_code=401,
            content={
                "error": {
                    "code": "authentication_failed",
                    "message": "认证失败",
                    "detail": {},
                }
            },
        )
    limiter.record_success(key)
    await audit.record(
        session,
        action="login.succeeded",
        actor_type="user",
        user_id=user.id,
        source="rest",
        ip=client_ip(request),
        user_agent=user_agent,
    )
    csrf_token = new_csrf_token()
    set_auth_cookies(
        response,
        request,
        user_id=user.id,
        session_epoch=user.session_epoch,
        csrf_token=csrf_token,
        runtime=runtime,
    )
    return AuthSessionOut(user=user_out(user), csrf_token=csrf_token)


@_auth.post(
    "/logout",
    summary="注销会话",
    status_code=204,
)
async def logout(
    request: Request,
    response: Response,
    session: ApiSession,
    user: ApiUser,
) -> Response:
    runtime: RuntimeSettings = request.state.runtime
    await UserService().bump_session_epoch(session, user)
    await AuditService().record(
        session,
        action="logout",
        actor_type="user",
        user_id=user.id,
        source="rest",
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    clear_auth_cookies(response, request, require_https=runtime.security.require_https)
    response.status_code = 204
    return response


@_auth.get("/me", summary="当前用户", response_model=AuthSessionOut)
async def me(
    request: Request,
    response: Response,
    user: ApiUser,
) -> AuthSessionOut:
    runtime: RuntimeSettings = request.state.runtime
    return emit_auth_session(request, response, user, runtime)


@router.patch("/me", summary="更新当前用户资料", response_model=AuthSessionOut)
async def patch_me(
    body: MeUpdateIn,
    request: Request,
    response: Response,
    session: ApiSession,
    user: ApiUser,
) -> AuthSessionOut:
    fields = body.model_dump(exclude_unset=True)
    if not fields:
        raise InvalidPayloadError("没有可更新的字段")
    updated = await UserService().update_profile(
        session,
        user,
        display_name=fields.get("display_name", UNSET),
        email=fields.get("email", UNSET),
        default_tzid=fields.get("default_tzid", UNSET),
        week_start=fields.get("week_start", UNSET),
        calendar_overlap_mode=fields.get("calendar_overlap_mode", UNSET),
        locale_preference=fields.get("locale_preference", UNSET),
        time_reminder_lead_minutes=fields.get("time_reminder_lead_minutes", UNSET),
        sync_settings=fields.get("sync_settings", UNSET),
    )
    await AuditService().record(
        session,
        action="profile.updated",
        actor_type="user",
        user_id=user.id,
        source="rest",
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
        detail={"fields": sorted(fields)},
    )
    runtime: RuntimeSettings = request.state.runtime
    return emit_auth_session(request, response, updated, runtime)


@router.post("/me/password", summary="修改登录密码", response_model=AuthSessionOut)
async def change_my_password(
    body: ChangePasswordIn,
    request: Request,
    response: Response,
    session: ApiSession,
    user: ApiUser,
) -> AuthSessionOut:
    runtime: RuntimeSettings = request.state.runtime
    ip = client_ip(request) or "unknown"
    key = f"password|{user.id}|{ip}"
    limiter = _limiter(runtime)
    limiter.check(key)
    try:
        updated = await UserService().change_password(
            session,
            user,
            current_password=body.current_password,
            new_password=body.new_password,
        )
    except InvalidPayloadError:
        limiter.record_failure(key)
        await AuditService().record(
            session,
            action="password.change.failed",
            actor_type="user",
            user_id=user.id,
            source="rest",
            ip=client_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
        # 与 admin.denied 相同：领域异常会 rollback，失败审计先提交。
        await session.commit()
        raise
    limiter.record_success(key)
    await AuditService().record(
        session,
        action="password.changed",
        actor_type="user",
        user_id=user.id,
        source="rest",
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    return emit_auth_session(request, response, updated, runtime)


@router.get(
    "/me/dav-credentials", summary="我的 DAV 应用密码", response_model=PageOut[MyDavCredentialOut]
)
async def list_my_dav_credentials(
    session: ApiSession,
    user: ApiUser,
    include_revoked: bool = True,
    limit: int | None = None,
    cursor: str | None = None,
) -> PageOut[MyDavCredentialOut]:
    page_size = clamp_limit(limit)
    rows = await UserService().list_dav_credentials_page(
        session,
        user_id=user.id,
        include_revoked=include_revoked,
        before_id=_credential_cursor_id(cursor),
        limit=page_size + 1,
    )
    page, next_cursor = _credential_page(rows, page_size, lambda item: item.credential.id)
    return PageOut(
        items=[
            MyDavCredentialOut(
                id=item.credential.id,
                key_version=item.credential.key_version,
                label=item.credential.label,
                display_id=_dav_display_id(item.credential.id),
                created_at=item.credential.created_at,
                last_used_at=item.credential.last_used_at,
                last_user_agent=item.credential.last_user_agent,
                expires_at=item.credential.expires_at,
                revoked_at=item.credential.revoked_at,
                show_original=item.credential.show_original,
            )
            for item in page
        ],
        next_cursor=next_cursor,
    )


@router.post(
    "/me/dav-credentials",
    summary="签发本人的 DAV 应用密码",
    response_model=MyDavCredentialCreatedOut,
    status_code=201,
)
async def create_my_dav_credential(
    body: MyCredentialCreateIn,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> MyDavCredentialCreatedOut:
    service = UserService()
    issued = await service.create_dav_password_for_user(
        session,
        user_id=user.id,
        label=body.label,
        show_original=body.show_original,
        expires_at=body.expires_at,
    )
    row = await service.get_dav_credential(session, issued.id)
    await AuditService().record(
        session,
        action="dav_credentials.issue",
        actor_type="user",
        user_id=user.id,
        source="rest",
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
        target_type="dav_credential",
        target_id=row.id,
        detail={
            "label": row.label,
            "expires_at": row.expires_at.isoformat() if row.expires_at else None,
        },
    )
    return MyDavCredentialCreatedOut(
        id=row.id,
        key_version=row.key_version,
        label=row.label,
        display_id=_dav_display_id(row.id),
        created_at=row.created_at,
        last_used_at=row.last_used_at,
        last_user_agent=row.last_user_agent,
        expires_at=row.expires_at,
        revoked_at=row.revoked_at,
        show_original=row.show_original,
        password=issued.password,
    )


@router.post(
    "/me/dav-credentials/{credential_id}/rotate",
    status_code=201,
    summary="原位轮换本人的 DavCredential",
)
async def rotate_my_dav_credential(
    credential_id: PluginApiTokenId,
    request: Request,
    response: Response,
    session: ApiSession,
    user: ApiUser,
) -> MyDavCredentialCreatedOut:
    """只返回一次新密钥，配置和到期日沿用原记录。"""
    row, value = await UserService().rotate_dav_password(
        session, user.id, credential_id, await _expected_key(request, session, user)
    )
    await _audit_rotation(request, session, user.id, "dav_credential", row.id, row.key_version)
    response.headers["Cache-Control"] = "private, no-store"
    return MyDavCredentialCreatedOut(
        id=row.id,
        key_version=row.key_version,
        label=row.label,
        created_at=row.created_at,
        last_used_at=row.last_used_at,
        expires_at=row.expires_at,
        revoked_at=None,
        display_id=_dav_display_id(row.id),
        show_original=row.show_original,
        last_user_agent=row.last_user_agent,
        password=value,
    )


@router.delete(
    "/me/dav-credentials/{credential_id}", summary="吊销本人的 DAV 应用密码", status_code=204
)
async def revoke_my_dav_credential(
    credential_id: int,
    request: Request,
    response: Response,
    session: ApiSession,
    user: ApiUser,
) -> Response:
    await lock_personal_credential(
        session,
        DavCredential,
        user.id,
        credential_id,
        await _expected_key(request, session, user),
        rotating=False,
    )
    row = await UserService().revoke_dav_credential(session, credential_id, user_id=user.id)
    await AuditService().record(
        session,
        action="dav_credentials.revoke",
        actor_type="user",
        user_id=user.id,
        source="rest",
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
        target_type="dav_credential",
        target_id=row.id,
        detail={"label": row.label},
    )
    response.status_code = 204
    return response


@router.patch(
    "/me/dav-credentials/{credential_id}",
    summary="更新 DAV 应用密码选项",
    response_model=MyDavCredentialOut,
)
async def patch_my_dav_credential(
    credential_id: int,
    body: MyCredentialPatchIn,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> MyDavCredentialOut:
    service = UserService()
    row = await service.update_dav_show_original(
        session, credential_id, show_original=body.show_original, user_id=user.id
    )
    await AuditService().record(
        session,
        action="dav_credentials.update",
        actor_type="user",
        user_id=user.id,
        source="rest",
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
        target_type="dav_credential",
        target_id=row.id,
        detail={"show_original": body.show_original},
    )
    return MyDavCredentialOut(
        id=row.id,
        key_version=row.key_version,
        label=row.label,
        display_id=_dav_display_id(row.id),
        created_at=row.created_at,
        last_used_at=row.last_used_at,
        last_user_agent=row.last_user_agent,
        expires_at=row.expires_at,
        revoked_at=row.revoked_at,
        show_original=row.show_original,
    )


@router.get("/me/mcp-permissions")
async def mcp_permissions(session: ApiSession, user: ApiUser) -> dict[str, str]:
    """返回本人可委托的插件工具及其版本化权限，不返回插件设置。"""
    return await plugin_scopes(session, user.id)


@router.put("/me/mcp-tokens/{token_id}/scopes", status_code=204)
async def replace_mcp_scopes(
    token_id: PluginApiTokenId,
    body: McpScopesIn,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> Response:
    """比较密钥和授权版本，防止旧网页覆盖刚收窄的范围。"""
    expected = await _expected_key(request, session, user)
    # 插件启停先由触发器锁用户策略，提交再锁令牌。此处同序，避免双方互等。
    await validate_scopes(session, user.id, body.scopes)
    row = await lock_personal_credential(
        session,
        McpToken,
        user.id,
        token_id,
        expected,
        rotating=True,
    )
    if row.scope_version != body.scope_version:
        raise InvalidPayloadError("授权已经变更，请刷新")
    row.scopes = body.scopes
    row.scope_version += 1
    await AuditService().record(
        session,
        action="mcp_tokens.scopes",
        actor_type="user",
        user_id=user.id,
        source="rest",
        ip=client_ip(request),
        target_type="mcp_token",
        target_id=row.id,
        detail={"scope_version": row.scope_version},
    )
    return Response(status_code=204)


@router.get("/me/mcp-tokens", summary="我的 MCP Token", response_model=PageOut[MyMcpTokenOut])
async def list_my_mcp_tokens(
    session: ApiSession,
    user: ApiUser,
    include_revoked: bool = True,
    limit: int | None = None,
    cursor: str | None = None,
) -> PageOut[MyMcpTokenOut]:
    page_size = clamp_limit(limit)
    rows = await McpTokenService().list_page(
        session,
        user_id=user.id,
        include_revoked=include_revoked,
        before_id=_credential_cursor_id(cursor),
        limit=page_size + 1,
    )
    page, next_cursor = _credential_page(rows, page_size, lambda item: item[0].id)
    return PageOut(
        items=[
            MyMcpTokenOut(
                id=token.id,
                scopes=sorted(LEGACY) if token.scopes is None else token.scopes,
                scope_version=token.scope_version,
                legacy=token.scopes is None,
                key_version=token.key_version,
                label=token.label,
                prefix=mcp_token_prefix(token.id),
                created_at=token.created_at,
                last_used_at=token.last_used_at,
                expires_at=token.expires_at,
                revoked_at=token.revoked_at,
                show_original=token.show_original,
            )
            for token, _ in page
        ],
        next_cursor=next_cursor,
    )


@router.post(
    "/me/mcp-tokens",
    summary="签发本人的 MCP Token",
    response_model=MyMcpTokenCreatedOut,
    status_code=201,
)
async def create_my_mcp_token(
    body: MyMcpTokenCreateIn,
    response: Response,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> MyMcpTokenCreatedOut:
    expires_at = body.expires_at if "expires_at" in body.model_fields_set else UNSET
    await _expected_key(request, session, user)
    scopes = body.scopes if "scopes" in body.model_fields_set else None
    if scopes is not None:
        await validate_scopes(session, user.id, scopes)
    response.headers["Cache-Control"] = "private, no-store"
    issued = await McpTokenService().issue_for_user(
        session,
        user_id=user.id,
        label=body.label,
        scopes=scopes,
        show_original=body.show_original,
        expires_at=expires_at,
    )
    await AuditService().record(
        session,
        action="mcp_tokens.issue",
        actor_type="user",
        user_id=user.id,
        source="rest",
        ip=client_ip(request),
        target_type="mcp_token",
        target_id=issued.token_id,
        detail={
            "expires_at": issued.expires_at.isoformat() if issued.expires_at else None,
        },
    )
    return MyMcpTokenCreatedOut(
        id=issued.token_id,
        scopes=sorted(LEGACY) if scopes is None else scopes,
        legacy=scopes is None,
        label=issued.label,
        prefix=mcp_token_prefix(issued.token_id),
        created_at=issued.created_at,
        last_used_at=None,
        expires_at=issued.expires_at,
        revoked_at=None,
        show_original=issued.show_original,
        token=issued.token,
    )


@router.post(
    "/me/mcp-tokens/{credential_id}/rotate", status_code=201, summary="原位轮换本人的 McpToken"
)
async def rotate_my_mcp_token(
    credential_id: PluginApiTokenId,
    request: Request,
    response: Response,
    session: ApiSession,
    user: ApiUser,
) -> MyMcpTokenCreatedOut:
    """只返回一次新密钥，配置和到期日沿用原记录。"""
    row, value = await McpTokenService().rotate_for_user(
        session, user.id, credential_id, await _expected_key(request, session, user)
    )
    await _audit_rotation(request, session, user.id, "mcp_token", row.id, row.key_version)
    response.headers["Cache-Control"] = "private, no-store"
    return MyMcpTokenCreatedOut(
        id=row.id,
        scopes=sorted(LEGACY) if row.scopes is None else row.scopes,
        scope_version=row.scope_version,
        legacy=row.scopes is None,
        key_version=row.key_version,
        label=row.label,
        created_at=row.created_at,
        last_used_at=row.last_used_at,
        expires_at=row.expires_at,
        revoked_at=None,
        prefix=mcp_token_prefix(row.id),
        show_original=row.show_original,
        token=value,
    )


@router.delete("/me/mcp-tokens/{token_id}", summary="吊销本人的 MCP Token", status_code=204)
async def revoke_my_mcp_token(
    token_id: int, request: Request, response: Response, session: ApiSession, user: ApiUser
) -> Response:
    await lock_personal_credential(
        session,
        McpToken,
        user.id,
        token_id,
        await _expected_key(request, session, user),
        rotating=False,
    )
    await McpTokenService().revoke(session, username=user.username, token_id=token_id)
    await AuditService().record(
        session,
        action="mcp_tokens.revoke",
        actor_type="user",
        user_id=user.id,
        source="rest",
        ip=client_ip(request),
        target_type="mcp_token",
        target_id=token_id,
    )
    response.status_code = 204
    return response


@router.patch(
    "/me/mcp-tokens/{token_id}", summary="更新 MCP Token 选项", response_model=MyMcpTokenOut
)
async def patch_my_mcp_token(
    token_id: int,
    body: MyCredentialPatchIn,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> MyMcpTokenOut:
    row = await McpTokenService().update_show_original(
        session, token_id, show_original=body.show_original, user_id=user.id
    )
    await AuditService().record(
        session,
        action="mcp_tokens.update",
        actor_type="user",
        user_id=user.id,
        source="rest",
        ip=client_ip(request),
        target_type="mcp_token",
        target_id=row.id,
        detail={"show_original": body.show_original},
    )
    return MyMcpTokenOut(
        id=row.id,
        scopes=sorted(LEGACY) if row.scopes is None else row.scopes,
        scope_version=row.scope_version,
        legacy=row.scopes is None,
        key_version=row.key_version,
        label=row.label,
        prefix=mcp_token_prefix(row.id),
        created_at=row.created_at,
        last_used_at=row.last_used_at,
        expires_at=row.expires_at,
        revoked_at=row.revoked_at,
        show_original=row.show_original,
    )


@router.get(
    "/me/widget-tokens", summary="我的 Widget Token", response_model=PageOut[MyWidgetTokenOut]
)
async def list_my_widget_tokens(
    session: ApiSession,
    user: ApiUser,
    include_revoked: bool = True,
    limit: int | None = None,
    cursor: str | None = None,
) -> PageOut[MyWidgetTokenOut]:
    page_size = clamp_limit(limit)
    rows = await WidgetTokenService().list_page(
        session,
        user_id=user.id,
        include_revoked=include_revoked,
        before_id=_credential_cursor_id(cursor),
        limit=page_size + 1,
    )
    page, next_cursor = _credential_page(rows, page_size, lambda item: item[0].id)
    return PageOut(
        items=[
            MyWidgetTokenOut(
                id=token.id,
                key_version=token.key_version,
                label=token.label,
                prefix=widget_token_prefix(token.id),
                allowed_cidrs=token.allowed_cidrs,
                created_at=token.created_at,
                last_used_at=token.last_used_at,
                expires_at=token.expires_at,
                revoked_at=token.revoked_at,
            )
            for token, _ in page
        ],
        next_cursor=next_cursor,
    )


@router.post(
    "/me/widget-tokens",
    summary="签发本人的 Widget Token",
    response_model=MyWidgetTokenCreatedOut,
    status_code=201,
)
async def create_my_widget_token(
    body: MyWidgetTokenCreateIn, request: Request, session: ApiSession, user: ApiUser
) -> MyWidgetTokenCreatedOut:
    expires_at = body.expires_at if "expires_at" in body.model_fields_set else UNSET
    issued = await WidgetTokenService().issue_for_user(
        session,
        user_id=user.id,
        label=body.label,
        allowed_cidrs=body.allowed_cidrs,
        expires_at=expires_at,
    )
    await AuditService().record(
        session,
        action="widget_tokens.issue",
        actor_type="user",
        user_id=user.id,
        source="rest",
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
        target_type="widget_token",
        target_id=issued.token_id,
        detail={
            "label": issued.label,
            "allowed_cidrs": issued.allowed_cidrs,
            "expires_at": issued.expires_at.isoformat() if issued.expires_at else None,
        },
    )
    return MyWidgetTokenCreatedOut(
        id=issued.token_id,
        label=issued.label,
        prefix=widget_token_prefix(issued.token_id),
        allowed_cidrs=issued.allowed_cidrs,
        created_at=issued.created_at,
        last_used_at=None,
        expires_at=issued.expires_at,
        revoked_at=None,
        token=issued.token,
    )


@router.post(
    "/me/widget-tokens/{credential_id}/rotate",
    status_code=201,
    summary="原位轮换本人的 WidgetToken",
)
async def rotate_my_widget_token(
    credential_id: PluginApiTokenId,
    request: Request,
    response: Response,
    session: ApiSession,
    user: ApiUser,
) -> MyWidgetTokenCreatedOut:
    """只返回一次新密钥，配置和到期日沿用原记录。"""
    row, value = await WidgetTokenService().rotate_for_user(
        session, user.id, credential_id, await _expected_key(request, session, user)
    )
    await _audit_rotation(request, session, user.id, "widget_token", row.id, row.key_version)
    response.headers["Cache-Control"] = "private, no-store"
    return MyWidgetTokenCreatedOut(
        id=row.id,
        key_version=row.key_version,
        label=row.label,
        created_at=row.created_at,
        last_used_at=row.last_used_at,
        expires_at=row.expires_at,
        revoked_at=None,
        prefix=widget_token_prefix(row.id),
        allowed_cidrs=row.allowed_cidrs,
        token=value,
    )


@router.delete("/me/widget-tokens/{token_id}", summary="吊销本人的 Widget Token", status_code=204)
async def revoke_my_widget_token(
    token_id: int, request: Request, response: Response, session: ApiSession, user: ApiUser
) -> Response:
    await lock_personal_credential(
        session,
        WidgetToken,
        user.id,
        token_id,
        await _expected_key(request, session, user),
        rotating=False,
    )
    await WidgetTokenService().revoke(session, username=user.username, token_id=token_id)
    await AuditService().record(
        session,
        action="widget_tokens.revoke",
        actor_type="user",
        user_id=user.id,
        source="rest",
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
        target_type="widget_token",
        target_id=token_id,
    )
    response.status_code = 204
    return response


@router.get(
    "/me/plugin-api-permissions",
    summary="可授予本人 Token 的 API 权限",
    response_model=MyPluginApiPermissionsOut,
)
async def list_my_plugin_api_permissions(
    session: ApiSession, user: ApiUser
) -> MyPluginApiPermissionsOut:
    """列出宿主权限及本人已启用的插件权限。"""
    permissions = await user_plugin_api_permissions(session, user.id)
    host_items = [
        MyPluginApiPermissionOut(
            plugin_id="@host",
            key=scope.removeprefix("host:"),
            scope=scope,
            title=title,
            description=description,
        )
        for scope, (title, description) in HOST_SCOPES.items()
    ]
    plugin_items = [
        MyPluginApiPermissionOut(
            plugin_id=item.plugin_id,
            key=item.key,
            scope=item.scope,
            title=item.title,
            description=item.description,
        )
        for item in permissions
    ]
    return MyPluginApiPermissionsOut(items=host_items + plugin_items)


@router.get(
    "/me/plugin-api-tokens",
    summary="我的 Plugin API Token",
    response_model=PageOut[MyPluginApiTokenOut],
)
async def list_my_plugin_api_tokens(
    session: ApiSession,
    user: ApiUser,
    include_revoked: bool = True,
    limit: int | None = None,
    cursor: str | None = None,
) -> PageOut[MyPluginApiTokenOut]:
    page_size = clamp_limit(limit)
    rows = await PluginApiTokenService().list_page(
        session,
        user_id=user.id,
        include_revoked=include_revoked,
        before_id=_credential_cursor_id(cursor),
        limit=page_size + 1,
    )
    page, next_cursor = _credential_page(rows, page_size, lambda item: item[0].id)
    return PageOut(
        items=[
            MyPluginApiTokenOut(
                id=token.id,
                key_version=token.key_version,
                label=token.label,
                prefix=plugin_api_token_prefix(token.id),
                scopes=list(token.scopes),
                created_at=token.created_at,
                expires_at=token.expires_at,
                last_used_at=token.last_used_at,
                revoked_at=token.revoked_at,
                last_used_ip=token.last_used_ip,
                last_used_user_agent=token.last_used_user_agent,
                last_used_route=token.last_used_route,
            )
            for token, _ in page
        ],
        next_cursor=next_cursor,
    )


def _plugin_api_token_created(issued: IssuedPluginApiToken) -> MyPluginApiTokenCreatedOut:
    return MyPluginApiTokenCreatedOut(
        key_version=issued.key_version,
        id=issued.token_id,
        label=issued.label,
        prefix=plugin_api_token_prefix(issued.token_id),
        scopes=list(issued.scopes),
        created_at=issued.created_at,
        expires_at=issued.expires_at,
        last_used_at=None,
        revoked_at=None,
        token=issued.token,
    )


@router.post(
    "/me/plugin-api-tokens",
    summary="签发本人的 Plugin API Token",
    response_model=MyPluginApiTokenCreatedOut,
    status_code=201,
)
async def create_my_plugin_api_token(
    body: MyPluginApiTokenCreateIn, request: Request, session: ApiSession, user: ApiUser
) -> MyPluginApiTokenCreatedOut:
    expires_at = body.expires_at if "expires_at" in body.model_fields_set else UNSET
    issued = await PluginApiTokenService().issue_for_user(
        session,
        user_id=user.id,
        label=body.label,
        scopes=body.scopes,
        expires_at=expires_at,
    )
    await AuditService().record(
        session,
        action="plugin_api_tokens.issue",
        actor_type="user",
        user_id=user.id,
        source="rest",
        ip=client_ip(request),
        user_agent=token_audit_user_agent(request.headers.get("user-agent")),
        target_type="plugin_api_token",
        target_id=issued.token_id,
        detail={
            "label": issued.label,
            "scopes": list(issued.scopes),
            "expires_at": issued.expires_at.isoformat() if issued.expires_at else None,
        },
    )
    return _plugin_api_token_created(issued)


@router.post(
    "/me/plugin-api-tokens/{token_id}/rotate",
    summary="轮换本人的 Plugin API Token",
    response_model=MyPluginApiTokenCreatedOut,
    status_code=201,
)
async def rotate_my_plugin_api_token(
    token_id: PluginApiTokenId,
    request: Request,
    response: Response,
    session: ApiSession,
    user: ApiUser,
) -> MyPluginApiTokenCreatedOut:
    """原位替换 PAT，保留授权、设备、有效期和历史。"""
    issued = await PluginApiTokenService().rotate_for_user(
        session, token_id, user_id=user.id, expected=await _expected_key(request, session, user)
    )
    await _audit_rotation(
        request, session, user.id, "plugin_api_token", token_id, issued.key_version
    )
    response.headers["Cache-Control"] = "private, no-store"
    return _plugin_api_token_created(issued)


@router.get(
    "/me/plugin-api-tokens/{token_id}/usage",
    summary="本人的 Plugin API Token 最近使用情况",
    response_model=MyPluginApiTokenUsageListOut,
)
async def list_my_plugin_api_token_usage(
    token_id: PluginApiTokenId, session: ApiSession, user: ApiUser
) -> MyPluginApiTokenUsageListOut:
    """查看本人令牌的最近调用。"""
    rows = await PluginApiTokenService().list_usage(session, token_id, user_id=user.id)
    return MyPluginApiTokenUsageListOut(
        items=[MyPluginApiTokenUsageOut.model_validate(row, from_attributes=True) for row in rows]
    )


@router.delete(
    "/me/plugin-api-tokens/{token_id}", summary="吊销本人的 Plugin API Token", status_code=204
)
async def revoke_my_plugin_api_token(
    token_id: int, request: Request, response: Response, session: ApiSession, user: ApiUser
) -> Response:
    await lock_personal_credential(
        session,
        PluginApiToken,
        user.id,
        token_id,
        await _expected_key(request, session, user),
        rotating=False,
    )
    row = await PluginApiTokenService().revoke_by_id(session, token_id, user_id=user.id)
    await AuditService().record(
        session,
        action="plugin_api_tokens.revoke",
        actor_type="user",
        user_id=user.id,
        source="rest",
        ip=client_ip(request),
        user_agent=token_audit_user_agent(request.headers.get("user-agent")),
        target_type="plugin_api_token",
        target_id=row.id,
        detail={"label": row.label},
    )
    response.status_code = 204
    return response


router.include_router(_auth)
