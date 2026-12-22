"""插件可提供给同步客户端读取的用户级数据项。"""

from __future__ import annotations

import inspect
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from fastapi.encoders import jsonable_encoder

from meridian.plugins.errors import PluginLoadError
from meridian.plugins.names import is_plugin_kind_for, plugin_kind_prefix

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from meridian.domain.app_settings.runtime import RuntimeSettings
    from meridian.plugins.sdk import PluginHost, PluginUserContext

SYNC_ITEM_ID_RE = re.compile(r"[a-z][a-z0-9_]{0,127}\Z")
SYNC_ITEM_NAME_RE = re.compile(r"[a-z][a-z0-9_]{0,63}\Z")


@dataclass(frozen=True, slots=True, kw_only=True)
class PluginSyncItemContext:
    """插件读取当前用户同步数据时可用的数据库会话和宿主 SDK。"""

    session: AsyncSession
    user_id: int
    host: PluginHost

    @property
    def user(self) -> PluginUserContext:
        """返回绑定当前同步用户的 SDK 上下文。"""
        return self.host.for_user(self.user_id)


SyncItemReader = Callable[[PluginSyncItemContext], Awaitable[Any]]


@dataclass(frozen=True, slots=True, kw_only=True)
class SyncItemRegistration:
    """已登记的插件同步数据项及其用户级读取回调。"""

    id: str
    name: str
    description: str
    reader: SyncItemReader
    owner_plugin_id: str
    live_kinds: tuple[str, ...] = ()


def validate_sync_item(item: SyncItemRegistration) -> None:
    """校验同步项元数据和所属插件的实时变更类型。"""
    if SYNC_ITEM_ID_RE.fullmatch(item.id) is None:
        raise ValueError("同步数据项 ID 必须匹配 ^[a-z][a-z0-9_]{0,127}$")
    if not item.name.strip() or len(item.name) > 120:
        raise ValueError("同步数据项名称不能为空且不得超过 120 个字符")
    if len(item.description) > 500:
        raise ValueError("同步数据项说明不得超过 500 个字符")
    expected_prefix = f"plugin_{item.owner_plugin_id}_"
    if not item.id.startswith(expected_prefix) or item.id == expected_prefix:
        raise ValueError("同步数据项 ID 必须使用所属插件的命名空间")
    if not callable(item.reader) or not inspect.iscoroutinefunction(item.reader):
        raise ValueError("同步数据项 reader 必须是 async 函数")
    if len(set(item.live_kinds)) != len(item.live_kinds):
        raise ValueError("同步数据项 live_kinds 不得重复")
    for kind in item.live_kinds:
        if not is_plugin_kind_for(kind, item.owner_plugin_id):
            raise ValueError(
                f"同步数据项实时变更类型 {kind!r} 必须匹配 "
                f"{plugin_kind_prefix(item.owner_plugin_id)}<name>"
            )


def registered_sync_items() -> tuple[SyncItemRegistration, ...]:
    """返回已启用插件登记的同步数据项。"""
    from meridian.plugins.context import plugin_is_enabled
    from meridian.plugins.loader import get_loaded_plugins

    registrations: list[SyncItemRegistration] = []
    ids: set[str] = set()
    for loaded in get_loaded_plugins().plugins.values():
        if not plugin_is_enabled(loaded.info.id):
            continue
        for item in loaded.context.sync_items:
            try:
                validate_sync_item(item)
            except ValueError as exc:
                raise PluginLoadError(
                    f"插件 {loaded.info.id} 的同步数据项无效：{exc}",
                    plugin_id=loaded.info.id,
                ) from exc
            if item.owner_plugin_id != loaded.info.id or any(
                kind not in loaded.context.live_kinds for kind in item.live_kinds
            ):
                raise PluginLoadError(
                    f"插件 {loaded.info.id} 的同步数据项登记信息不匹配",
                    plugin_id=loaded.info.id,
                )
            if item.id in ids:
                raise PluginLoadError(
                    f"重复插件同步数据项 {item.id}",
                    plugin_id=loaded.info.id,
                )
            ids.add(item.id)
            registrations.append(item)
    return tuple(sorted(registrations, key=lambda item: item.id))


async def registered_sync_items_for_user(
    session: AsyncSession, user_id: int
) -> tuple[SyncItemRegistration, ...]:
    """返回当前用户启用的插件同步数据项。"""
    from meridian.domain.plugin_settings.service import PluginSettingsService

    items = registered_sync_items()
    if not items:
        return ()
    enabled_ids = await PluginSettingsService().enabled_plugin_ids_for_user(session, user_id)
    return tuple(item for item in items if item.owner_plugin_id in enabled_ids)


async def read_sync_item(
    item_id: str,
    *,
    session: AsyncSession,
    user_id: int,
    runtime: RuntimeSettings,
) -> Any:
    """按用户读取插件同步项，并把结果转换成 JSON 兼容数据。"""
    registrations = {item.id: item for item in registered_sync_items()}
    item = registrations.get(item_id)
    if item is None:
        raise KeyError(item_id)

    from meridian.plugins.loader import get_loaded_plugins

    loaded = get_loaded_plugins().get(item.owner_plugin_id)
    if loaded is None:
        raise KeyError(item_id)
    context = PluginSyncItemContext(
        session=session,
        user_id=user_id,
        host=loaded.context.host(runtime),
    )
    if not await context.user.is_enabled(session):
        raise KeyError(item_id)
    result = await item.reader(context)
    return jsonable_encoder(result)


def plugin_is_enabled(plugin_id: str) -> bool:
    """延迟导入插件开关查询，避免 SDK 模块导入环。"""
    from meridian.plugins.context import plugin_is_enabled as is_enabled

    return is_enabled(plugin_id)
