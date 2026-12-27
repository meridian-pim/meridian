"""管理侧插件列表与设置。"""

from __future__ import annotations

from fastapi import APIRouter, Request
from sqlalchemy import select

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
    RemovedPluginOut,
)
from meridian.core.errors import InvalidPayloadError, NotFoundError, PermissionDeniedError
from meridian.db.models.user import User
from meridian.domain.plugin_settings.service import PluginSettingEntry, PluginSettingsService
from meridian.plugins.catalog import clear_removed, removed_plugins
from meridian.plugins.execution import execute
from meridian.plugins.loader import get_loaded_plugins
from meridian.plugins.worker import WorkerError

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
async def admin_list_plugins(
    request: Request, session: ApiSession, user: ApiAdmin
) -> PluginListOut:
    del user
    settings = request.app.state.settings
    registry = get_loaded_plugins()
    removed = await removed_plugins(
        session, settings.meridian_plugins_dir, safe_mode=settings.meridian_plugins_safe_mode
    )
    items = PluginSettingsService().summaries()
    return PluginListOut(
        removed=[RemovedPluginOut.model_validate(row) for row in removed],
        unavailable=registry.unavailable,
        items=[
            PluginSummaryOut(
                id=item.id,
                name=item.name,
                version=item.version,
                origin=item.origin,
                enabled=item.enabled,
                can_run_admin="admin" in registry.plugins[item.id].context.v2_scopes,
                has_user_settings=item.has_user_settings,
                has_admin_settings=item.has_admin_settings,
            )
            for item in items
        ],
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
        raise NotFoundError("插件不存在")
    return PluginSummaryOut(
        id=match.id,
        name=match.name,
        version=match.version,
        origin=match.origin,
        enabled=match.enabled,
        can_run_admin="admin" in get_loaded_plugins().plugins[plugin_id].context.v2_scopes,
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


@router.delete("/{plugin_id}/configuration", status_code=204, summary="清除已移除插件的全站配置")
async def clear_plugin_configuration(
    plugin_id: str, request: Request, session: ApiSession, user: ApiAdmin
) -> None:
    """重新核对目录后清理个人与全局配置。"""
    settings = request.app.state.settings
    await clear_removed(
        session,
        settings.meridian_plugins_dir,
        plugin_id,
        safe_mode=settings.meridian_plugins_safe_mode,
    )


@router.post("/{plugin_id}/run", summary="执行插件管理操作")
async def run_admin_plugin(
    plugin_id: str, request: Request, session: ApiSession, user: ApiAdmin
) -> dict[str, int]:
    """仅允许管理员执行已声明的管理入口。"""
    plugin = get_loaded_plugins().get(plugin_id)
    if not plugin or not plugin.context.is_enabled() or "admin" not in plugin.context.v2_scopes:
        raise NotFoundError("插件管理操作不可用")
    try:
        result = await execute(
            session,
            request.state.runtime,
            plugin.info,
            plugin.module,
            user=None,
            scope="admin",
            entry="run_admin",
        )
    except (WorkerError, TimeoutError, OSError, ValueError) as exc:
        raise InvalidPayloadError("插件管理操作未完成") from exc
    if not await session.scalar(
        select(User.is_admin)
        .where(User.id == user.id, User.is_active.is_(True), User.deleted_at.is_(None))
        .with_for_update(read=True)
    ):
        raise PermissionDeniedError("管理员权限已失效")
    if any(type(value) is not int for value in result.values()):
        raise InvalidPayloadError("管理操作须返回计数")
    return result


def _patch_tuples(
    items: list[PluginSettingWriteIn],
) -> list[tuple[str, object | None, bool]]:
    return [(item.key, item.value, item.unset) for item in items]
