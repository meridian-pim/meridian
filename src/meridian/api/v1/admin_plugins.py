"""管理侧插件列表与设置。"""

from __future__ import annotations

from fastapi import APIRouter

from meridian.api.deps import ApiAdmin, ApiSession
from meridian.api.schemas.admin import SettingScalar
from meridian.api.schemas.plugins import (
    PluginEnabledPatchIn,
    PluginListOut,
    PluginSettingOut,
    PluginSettingsOut,
    PluginSettingsPatchIn,
    PluginSettingValue,
    PluginSettingWriteIn,
    PluginSummaryOut,
)
from meridian.domain.plugin_settings.service import PluginSettingEntry, PluginSettingsService

router = APIRouter(prefix="/admin/plugins", tags=["admin-plugins"])


def _scalar(value: object) -> SettingScalar | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value
    return str(value)


def _setting_value(value: object) -> PluginSettingValue | None:
    if isinstance(value, list) and all(
        isinstance(item, int) and not isinstance(item, bool) for item in value
    ):
        return value
    return _scalar(value)


def _setting_out(entry: PluginSettingEntry) -> PluginSettingOut:
    value: PluginSettingValue | None
    default: PluginSettingValue | None
    if entry.secret:
        value = None
        default = None
    else:
        value = _setting_value(entry.value)
        default = _setting_value(entry.default)
    return PluginSettingOut(
        key=entry.key,
        value=value,
        default=default,
        type=str(entry.type),
        allowed_values=None if entry.choices is None else list(entry.choices),
        minimum=entry.minimum,
        maximum=entry.maximum,
        collection_kind=entry.collection_kind,
        collection_writable_only=entry.collection_writable_only,
        visible_when_key=entry.visible_when_key,
        visible_when_equals=entry.visible_when_equals,
        description=entry.description,
        notes=entry.notes,
        overridden=entry.overridden,
        secret=entry.secret,
    )


@router.get("", summary="已加载插件列表")
async def admin_list_plugins(user: ApiAdmin) -> PluginListOut:
    del user
    items = PluginSettingsService().summaries()
    return PluginListOut(
        items=[
            PluginSummaryOut(
                id=item.id,
                name=item.name,
                version=item.version,
                origin=item.origin,
                enabled=item.enabled,
                has_user_settings=item.has_user_settings,
                has_admin_settings=item.has_admin_settings,
            )
            for item in items
        ]
    )


@router.patch("/{plugin_id}", summary="启用或禁用插件")
async def admin_patch_plugin(
    plugin_id: str,
    body: PluginEnabledPatchIn,
    session: ApiSession,
    user: ApiAdmin,
) -> PluginSummaryOut:
    service = PluginSettingsService()
    await service.patch_admin(
        session,
        plugin_id,
        [("enabled", body.enabled, False)],
        actor_id=user.id,
    )
    match = next((item for item in service.summaries() if item.id == plugin_id), None)
    if match is None:
        from meridian.core.errors import NotFoundError

        raise NotFoundError("插件不存在")
    return PluginSummaryOut(
        id=match.id,
        name=match.name,
        version=match.version,
        origin=match.origin,
        enabled=match.enabled,
        has_user_settings=match.has_user_settings,
        has_admin_settings=match.has_admin_settings,
    )


@router.get("/{plugin_id}/settings", summary="插件管理侧设置")
async def admin_list_plugin_settings(
    plugin_id: str,
    session: ApiSession,
    user: ApiAdmin,
) -> PluginSettingsOut:
    del user
    entries = await PluginSettingsService().list_admin(session, plugin_id)
    return PluginSettingsOut(items=[_setting_out(entry) for entry in entries])


@router.patch("/{plugin_id}/settings", summary="写入插件管理侧设置")
async def admin_patch_plugin_settings(
    plugin_id: str,
    body: PluginSettingsPatchIn,
    session: ApiSession,
    user: ApiAdmin,
) -> PluginSettingsOut:
    items = _patch_tuples(body.items)
    entries = await PluginSettingsService().patch_admin(session, plugin_id, items, actor_id=user.id)
    return PluginSettingsOut(items=[_setting_out(entry) for entry in entries])


def _patch_tuples(
    items: list[PluginSettingWriteIn],
) -> list[tuple[str, object | None, bool]]:
    return [(item.key, item.value, item.unset) for item in items]
