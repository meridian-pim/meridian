"""MCP 本人普通偏好、插件状态与审核后的个人设置。"""

from __future__ import annotations

from hashlib import sha256
from typing import Any

from mcp.server import MCPServer

from meridian.core.errors import ConflictError, InvalidPayloadError, NotFoundError
from meridian.domain.plugin_settings.personal import (
    PersonalAccess,
    personal_access,
    personal_options,
)
from meridian.domain.plugin_settings.service import PluginSettingsService, lock_plugin_settings
from meridian.domain.users.service import UserService
from meridian.mcp.context import current_principal
from meridian.mcp.tools._business import transaction

_PREFERENCES = {
    "locale_preference": str,
    "default_tzid": str,
    "week_start": int,
    "calendar_overlap_mode": str,
    "time_reminder_lead_minutes": int,
}


def _preferences(user: Any) -> dict[str, Any]:
    values = {key: getattr(user, key) for key in _PREFERENCES}
    return {"values": values, "revision": sha256(repr((user.id, values)).encode()).hexdigest()}


async def _access(session: Any, uid: int, pid: str, mode: str) -> PersonalAccess:
    principal = current_principal()
    if (pid, mode) not in principal.managed:
        raise NotFoundError("请在网页核对插件授权")
    if mode in ("toggle", "configure"):
        await lock_plugin_settings(session, pid, writing=True)
    access = await personal_access(session, uid, pid)
    if not access or access.grants.get(mode) not in principal.scopes:
        raise NotFoundError("请在网页核对插件授权")
    return access


def register(server: MCPServer[Any]) -> None:
    """注册个人管理工具，只有凭据网页能授予权限。"""

    @server.tool(
        name="preferences_get",
        description="读取本人语言、时区、周起始、日程重叠显示和工时提醒提前分钟数。",
    )
    async def preferences_get() -> dict[str, Any]:
        async with transaction() as (session, uid):
            return _preferences(await UserService().active_profile(session, uid))

    @server.tool(
        name="preferences_update",
        description="用 preferences_get 的 revision 局部更新 changes。locale_preference: auto/zh-CN/en-US；default_tzid: IANA；week_start: 1–7；calendar_overlap_mode: overlay/separate/readable；time_reminder_lead_minutes: 0–1440。",
    )
    async def preferences_update(revision: str, changes: dict[str, Any]) -> dict[str, Any]:
        async with transaction() as (session, uid):
            if not changes or any(
                type(value) is not _PREFERENCES.get(key) for key, value in changes.items()
            ):
                raise InvalidPayloadError("只允许修改列出的五项普通偏好，请检查类型")
            service = UserService()
            user = await service.active_profile(session, uid, lock=True)
            if _preferences(user)["revision"] != revision:
                raise ConflictError("偏好已变化，请重新读取")
            return _preferences(await service.update_profile(session, user, **changes))

    @server.tool(
        name="my_plugins",
        description="列出已委托查看的个人插件状态及版本。强制启用或不支持安全切换时请在网页处理。",
    )
    async def my_plugins() -> dict[str, Any]:
        async with transaction() as (session, uid):
            items = []
            for pid, mode in sorted(current_principal().managed):
                access = await _access(session, uid, pid, mode)
                items.append(
                    {
                        "plugin_id": pid,
                        "enabled": access.enabled,
                        "forced": access.forced,
                        "revision": access.revision,
                        "can_toggle": current_principal().writes
                        and access.grants.get("toggle") in current_principal().scopes,
                    }
                )
            return {"items": items}

    @server.tool(
        name="my_plugin_toggle",
        description="用 my_plugins 的 revision 设置本人启停。关闭使原业务与设置委托失效，重新启用不会恢复授权。",
    )
    async def my_plugin_toggle(plugin_id: str, enabled: bool, revision: str) -> dict[str, Any]:
        async with transaction() as (session, uid):
            access = await _access(session, uid, plugin_id, "toggle")
            if access.revision != revision:
                raise ConflictError("启停状态已变化，请重新读取")
            if access.enabled != enabled:
                await PluginSettingsService().set_user_enabled(
                    session, plugin_id, uid, enabled=enabled
                )
            return {"plugin_id": plugin_id, "enabled": enabled}

    @server.tool(
        name="my_plugin_settings", description="读取已启用插件开放的普通选项、取值限制和版本。"
    )
    async def my_plugin_settings(plugin_id: str) -> dict[str, Any]:
        async with transaction() as (session, uid):
            access = await _access(session, uid, plugin_id, "options")
            return await personal_options(session, uid, access)

    @server.tool(
        name="my_plugin_update",
        description="按 my_plugin_settings 的 revision 和 fields 局部提交 changes。连接或授权请在网页处理。",
    )
    async def my_plugin_update(
        plugin_id: str, revision: str, changes: dict[str, Any]
    ) -> dict[str, Any]:
        async with transaction() as (session, uid):
            access = await _access(session, uid, plugin_id, "configure")
            return await personal_options(session, uid, access, revision=revision, changes=changes)
