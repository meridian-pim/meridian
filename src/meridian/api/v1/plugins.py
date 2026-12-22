"""用户侧插件列表、启用状态与设置。"""

from __future__ import annotations

from fastapi import APIRouter

from meridian.api.deps import ApiSession, ApiUser
from meridian.api.schemas.plugins import (
    PluginEnabledPatchIn,
    PluginListOut,
    PluginSettingsOut,
    PluginSettingsPatchIn,
    PluginSummaryOut,
)
from meridian.api.v1.admin_plugins import _patch_tuples, _setting_out
from meridian.domain.plugin_settings.service import PluginSettingsService

router = APIRouter(prefix="/plugins", tags=["plugins"])


@router.get("", summary="当前用户可见的插件")
async def list_plugins(session: ApiSession, user: ApiUser) -> PluginListOut:
    items = await PluginSettingsService().user_summaries(session, user.id)
    return PluginListOut(
        items=[PluginSummaryOut.model_validate(item, from_attributes=True) for item in items]
    )


@router.patch("/{plugin_id}/enabled", summary="设置当前用户的插件启用状态")
async def patch_plugin_enabled(
    plugin_id: str,
    body: PluginEnabledPatchIn,
    session: ApiSession,
    user: ApiUser,
) -> PluginSummaryOut:
    """仅改登录用户的开关。"""
    item = await PluginSettingsService().set_user_enabled(
        session, plugin_id, user.id, enabled=body.enabled
    )
    return PluginSummaryOut.model_validate(item, from_attributes=True)


@router.get("/{plugin_id}/settings", summary="插件用户侧设置")
async def list_plugin_settings(
    plugin_id: str,
    session: ApiSession,
    user: ApiUser,
) -> PluginSettingsOut:
    entries = await PluginSettingsService().list_user(session, plugin_id, user_id=user.id)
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
