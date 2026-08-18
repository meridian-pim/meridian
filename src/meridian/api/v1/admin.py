"""管理只读系统信息（完整管理 UI 在 Phase 9）。"""

from __future__ import annotations

from fastapi import APIRouter, Request

from meridian import __version__
from meridian.api.deps import ApiUser
from meridian.core.urls import join_public_url
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.app_settings.service import pending_restart_keys

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/system", summary="系统状态")
async def admin_system(request: Request, user: ApiUser) -> dict[str, object]:
    del user
    runtime: RuntimeSettings = request.state.runtime
    settings = request.app.state.settings
    return {
        "name": "meridian",
        "version": __version__,
        "base_url": join_public_url(runtime.server.base_url),
        "pending_restart": pending_restart_keys(runtime),
        "restart_strategy": settings.restart_strategy,
    }
