"""公开的首次向导：仅在还没有任何用户时可用。"""

from __future__ import annotations

from fastapi import APIRouter, Request, Response
from sqlalchemy import text

from meridian.api.deps import ApiSession, client_ip
from meridian.api.schemas.auth import AuthSessionOut
from meridian.api.schemas.common import _ERROR_SCHEMA, COMMON_ERROR_RESPONSES
from meridian.api.schemas.setup import SetupDefaultsOut, SetupIn, SetupStatusOut
from meridian.api.v1.auth import _limiter, emit_auth_session
from meridian.core.errors import SetupAlreadyCompleteError
from meridian.core.urls import join_public_url
from meridian.domain.app_settings.service import AppSettingsService
from meridian.domain.audit.service import AuditService
from meridian.domain.users.service import UserService

router = APIRouter(tags=["setup"])

_SETUP_LOCK_NS = 872014
_SETUP_LOCK_KEY = 1


async def _lock_setup(session: ApiSession) -> None:
    await session.execute(
        text("SELECT pg_advisory_xact_lock(:ns, :key)"),
        {"ns": _SETUP_LOCK_NS, "key": _SETUP_LOCK_KEY},
    )


@router.get("/setup", summary="是否需要首次向导", response_model=SetupStatusOut)
async def setup_status(session: ApiSession) -> SetupStatusOut:
    runtime = await AppSettingsService().get_snapshot(session)
    needs_setup = await UserService().count_alive(session) == 0
    return SetupStatusOut(
        needs_setup=needs_setup,
        defaults=SetupDefaultsOut(
            tzid=runtime.users.default_tzid,
            week_start=1,
            base_url=join_public_url(runtime.server.base_url),
        ),
    )


@router.post(
    "/setup",
    summary="创建第一个管理员并完成简单初始配置",
    response_model=AuthSessionOut,
    responses={
        409: {
            "description": "实例已初始化",
            "content": {
                "application/json": {
                    "schema": _ERROR_SCHEMA,
                    "example": {
                        "error": {
                            "code": "setup_already_complete",
                            "message": "此实例已经完成初始设置",
                            "detail": {},
                        }
                    },
                }
            },
        },
        429: {
            **COMMON_ERROR_RESPONSES[429],
            "description": "请求过频",
        },
    },
)
async def complete_setup(
    body: SetupIn,
    request: Request,
    response: Response,
    session: ApiSession,
) -> AuthSessionOut:
    runtime = await AppSettingsService().get_snapshot(session)
    request.state.runtime = runtime
    ip = client_ip(request) or "unknown"
    limiter = _limiter(runtime)
    limiter.check(f"setup|{ip}")

    await _lock_setup(session)
    users = UserService()
    if await users.count_alive(session) > 0:
        raise SetupAlreadyCompleteError("此实例已经完成初始设置")

    tzid = (body.tzid or runtime.users.default_tzid).strip() or runtime.users.default_tzid
    user = await users.create_user(
        session,
        username=body.username,
        password=body.password,
        tzid=tzid,
        runtime=runtime,
        display_name=body.display_name,
        is_admin=True,
        week_start=body.week_start,
    )

    settings = AppSettingsService()
    if body.tzid is not None:
        runtime = await settings.set(
            session,
            "users.default_tzid",
            tzid,
            actor_id=user.id,
            source="setup",
        )
        request.state.runtime = runtime
    if body.base_url is not None:
        stripped = body.base_url.strip()
        if stripped:
            runtime = await settings.set(
                session,
                "server.base_url",
                stripped,
                actor_id=user.id,
                source="setup",
            )
            request.state.runtime = runtime

    await AuditService().record(
        session,
        action="setup.completed",
        actor_type="user",
        user_id=user.id,
        source="rest",
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
        detail={"username": user.username},
    )
    limiter.record_success(f"setup|{ip}")
    return emit_auth_session(request, response, user, runtime)
