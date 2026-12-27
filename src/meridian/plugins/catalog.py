"""记录成功装入的目录插件，供移除代码后的配置管理使用。"""

from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.errors import NotFoundError
from meridian.db.models.app_settings import AppSetting
from meridian.db.models.plugin_storage import PluginStorage
from meridian.db.models.user_plugin_setting import UserPluginSetting
from meridian.domain.plugin_settings.storage import PluginStorageService
from meridian.plugins.loader import get_loaded_plugins
from meridian.plugins.manifest import PLUGIN_ID_RE

_INSTALL_KEY = "sdk.install"


def _directory(root: Path) -> str:
    return hashlib.sha256(str(root.absolute()).encode()).hexdigest()


async def remember_installations(session: AsyncSession) -> None:
    """仅记录宿主确认的插件标识、显示名称、版本和目录摘要。"""
    for plugin in get_loaded_plugins().plugins.values():
        if not plugin.context.v2_scopes:
            continue
        info = plugin.info
        store = PluginStorageService(info.id)
        metadata = {
            "name": info.name,
            "version": info.version,
            "root": _directory(info.path.parent),
        }
        if await store.get_instance(session, _INSTALL_KEY) != metadata:
            await store.set_instance(session, _INSTALL_KEY, metadata)


async def removed_plugins(
    session: AsyncSession, root: Path | None, *, safe_mode: bool
) -> list[dict[str, str]]:
    """部署目录不可读、安全模式、加载故障时避免误判为移除。"""
    if root is None or safe_mode:
        return []
    registry = get_loaded_plugins()
    try:
        present = await asyncio.to_thread(lambda: {p.name for p in root.iterdir()})
    except OSError:
        return []
    query = (
        select(PluginStorage)
        .where(PluginStorage.key == _INSTALL_KEY)
        .order_by(PluginStorage.plugin_id)
    )
    items = []
    for row in await session.scalars(query):
        data = row.value
        key = row.plugin_id
        if (
            key in present
            or registry.get(key)
            or key in registry.unavailable
            or not PLUGIN_ID_RE.fullmatch(key)
            or not isinstance(data, dict)
            or data.get("root") != _directory(root)
        ):
            continue
        items.append(
            {"id": key, "name": str(data.get("name", key)), "version": str(data.get("version", ""))}
        )
    return items


async def clear_removed(
    session: AsyncSession, root: Path | None, plugin_id: str, *, safe_mode: bool
) -> None:
    """显式清理全部用户和实例配置，保留业务资源、私有数据和映射。"""
    marker = await session.get(PluginStorage, (plugin_id, _INSTALL_KEY), with_for_update=True)
    if marker is None or not any(
        row["id"] == plugin_id for row in await removed_plugins(session, root, safe_mode=safe_mode)
    ):
        raise NotFoundError("插件未移除或目录不可核实")
    await session.execute(
        delete(AppSetting).where(AppSetting.key.startswith(f"plugin.{plugin_id}.", autoescape=True))
    )
    await session.execute(delete(UserPluginSetting).where(UserPluginSetting.plugin_id == plugin_id))
    await session.delete(marker)
