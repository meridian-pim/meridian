"""REST 会话认证：登录密码签发 cookie，与 DAV 应用密码分离。

``/me`` 写接口挂在本路由上（去掉 ``/auth`` 前缀后的显式路径），因为
``api/v1/__init__.py`` 只 include 已有 router，不宜再加独立 ``me`` 模块。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from meridian.api.csrf import new_csrf_token
from meridian.api.deps import ApiSession, ApiUser, client_ip
from meridian.api.schemas.auth import AuthSessionOut, ChangePasswordIn, LoginIn, MeUpdateIn, UserOut
from meridian.api.schemas.common import COMMON_ERROR_RESPONSES
from meridian.api.session import (
    CSRF_COOKIE,
    clear_auth_cookies,
    dump_session,
    set_csrf_cookie,
    set_session_cookie,
)
from meridian.core.errors import InvalidPayloadError
from meridian.core.rate_limit import get_limiter
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.app_settings.service import AppSettingsService
from meridian.domain.audit.service import AuditService
from meridian.domain.users.service import UNSET, UserService

router = APIRouter(tags=["auth"])
_auth = APIRouter(prefix="/auth")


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
    csrf_token = request.cookies.get(CSRF_COOKIE) or new_csrf_token()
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


router.include_router(_auth)
