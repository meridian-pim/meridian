"""用户侧插件列表与设置。禁用或无用户描述符时 404。"""

from __future__ import annotations

from fastapi import APIRouter

from meridian.api.deps import ApiSession, ApiUser
from meridian.api.schemas.plugins import (
    PluginListOut,
    PluginSettingsOut,
    PluginSettingsPatchIn,
    PluginSummaryOut,
)
from meridian.api.v1.admin_plugins import _patch_tuples, _setting_out
from meridian.domain.plugin_settings.service import PluginSettingsService

router = APIRouter(prefix="/plugins", tags=["plugins"])


@router.get("", summary="当前用户可见的插件")
async def list_plugins(user: ApiUser) -> PluginListOut:
    del user
    items = PluginSettingsService().summaries(user_visible=True)
    return PluginListOut(
        items=[
            PluginSummaryOut(
                id=item.id,
                name=item.name,
                version=item.version,
                origin=item.origin,  # type: ignore[arg-type]
                enabled=item.enabled,
                has_user_settings=item.has_user_settings,
                has_admin_settings=item.has_admin_settings,
            )
            for item in items
        ]
    )


@router.get("/{plugin_id}/settings", summary="插件用户侧设置")
async def list_plugin_settings(
    plugin_id: str,
    session: ApiSession,
    user: ApiUser,
) -> PluginSettingsOut:
    entries = await PluginSettingsService().list_user(
        session, plugin_id, user_id=user.id
    )
    return PluginSettingsOut(items=[_setting_out(entry) for entry in entries])


@router.patch("/{plugin_id}/settings", summary="写入插件用户侧设置")
async def patch_plugin_settings(
    plugin_id: str,
    body: PluginSettingsPatchIn,
    session: ApiSession,
    user: ApiUser,
) -> PluginSettingsOut:
    entries = await PluginSettingsService().patch_user(
        session,
        plugin_id,
        _patch_tuples(body.items),
        user_id=user.id,
    )
    return PluginSettingsOut(items=[_setting_out(entry) for entry in entries])
