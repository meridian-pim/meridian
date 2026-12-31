"""宿主审核的个人设置投影。普通网页表单需要整批读取及连接联动，这里只读写白名单行。"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import get_clock
from meridian.core.errors import ConflictError, InvalidPayloadError, NotFoundError
from meridian.core.settings_registry import SettingDescriptor, SettingType
from meridian.db.models.app_settings import AppSetting
from meridian.db.models.mcp_token import McpPolicyVersion
from meridian.db.models.user_plugin_setting import UserPluginSetting
from meridian.domain.app_settings.redact import is_secret_setting_key
from meridian.domain.plugin_settings.service import PluginSettingsService, _policy
from meridian.plugins.context import LoadedPlugin
from meridian.plugins.declarations import Declaration
from meridian.plugins.loader import get_loaded_plugins

# 审核单位为实际代码或完整声明，不能仅凭插件 ID、字段名或自报类型开放。
_EXAMPLE = "f926927dae5f7652c98b3824ce039291ed7a43f6f9eda8b94bdbc828bac2f24d"
_CALENDAR = "34ebdd15d9099a590b15ec17dc65e0f9a5421671baa92ec92b7d55e7f6f0efc7"
_RULES: dict[str, dict[str, tuple[SettingType, int | None, int | None, tuple[str, ...] | None]]] = {
    _EXAMPLE: {"show_badge": (SettingType.BOOL, None, None, None)},
    _CALENDAR: {
        "display_mode": (SettingType.STR, None, None, ("compact", "comfortable")),
        "page_size": (SettingType.INT, 1, 100, None),
    },
}


def _fingerprint(plugin: LoadedPlugin) -> str:
    if isinstance(plugin.module, Declaration):
        return sha256(plugin.module.model_dump_json().encode()).hexdigest()
    return plugin.context.mcp_revision


def _reviewed(plugin: LoadedPlugin) -> dict[str, SettingDescriptor]:
    code = _fingerprint(plugin)
    if (plugin.info.id, plugin.info.origin, code) not in {
        ("example", "in-tree", _EXAMPLE),
        ("calendar_tools", "dir", _CALENDAR),
    }:
        return {}
    descriptors = {d.key: d for d in plugin.context.user_settings}
    result = {}
    for key, shape in _RULES[code].items():
        d = descriptors.get(key)
        if (
            not d
            or d.secret
            or is_secret_setting_key(key)
            or d.validator
            or d.visible_when_key
            or not d.takes_effect_immediately
            or (d.type, d.minimum, d.maximum, d.choices) != shape
            or any(other.visible_when_key == key for other in descriptors.values())
        ):
            return {}
        result[key] = d
    return result


def _digest(*parts: object) -> str:
    return sha256(repr(parts).encode()).hexdigest()[:32]


@dataclass(frozen=True)
class PersonalAccess:
    """本次授权允许的管理动作，启停不改变 SDK 授权。"""

    plugin_id: str
    enabled: bool
    forced: bool
    revision: str
    grants: dict[str, str]


async def personal_access(session: AsyncSession, uid: int, pid: str) -> PersonalAccess | None:
    """即使启用状态有缓存，管理员关闭和个人撤权也以数据库为准。"""
    plugin = get_loaded_plugins().get(pid)
    if not plugin or not plugin.context.is_enabled():
        return None
    enabled = await session.scalar(
        select(AppSetting.value).where(AppSetting.key == f"plugin.{pid}.enabled")
    )
    policy = await _policy(session, plugin)
    if (
        (enabled is not None and enabled is not True)
        or not policy.allows(uid)
        or policy.mode not in ("默认关闭", "默认开启", "强制开启")
    ):
        return None
    service = PluginSettingsService()
    active = await service.is_user_enabled(session, pid, uid)
    personal = f"{pid}:{uid}"
    consent = f"consent:{personal}"
    versions = dict(
        (
            await session.execute(
                select(McpPolicyVersion.key, McpPolicyVersion.version).where(
                    McpPolicyVersion.key.in_([pid, personal, consent])
                )
            )
        )
        .tuples()
        .all()
    )
    base = _digest(
        uid,
        pid,
        plugin.info.origin,
        plugin.info.version,
        _fingerprint(plugin),
        versions.get(pid, 0),
        versions.get(consent, 0),
    )
    revision = _digest(base, active, versions.get(personal, 0))
    grants = {"status": base}
    forced = policy.mode == "强制开启"
    reviewed = _reviewed(plugin)
    if reviewed and (
        not plugin.context.v2_scopes or pid in await service._granted_plugins(session, uid)
    ):
        if not forced:
            grants["toggle"] = base
        if active:
            grants.update(options=revision, configure=revision)
    return PersonalAccess(
        pid,
        active,
        forced,
        revision,
        {mode: f"plugin:{pid}:{mode}:{digest}" for mode, digest in grants.items()},
    )


def _checked(d: SettingDescriptor, value: object) -> object:
    if d.type == SettingType.BOOL and type(value) is bool:
        return value
    if (
        d.type == SettingType.INT
        and type(value) is int
        and d.minimum is not None
        and d.maximum is not None
        and d.minimum <= value <= d.maximum
    ):
        return value
    if d.type == SettingType.STR and type(value) is str and d.choices and value in d.choices:
        return value
    raise InvalidPayloadError("设置值无效，请在网页核对")


async def personal_options(
    session: AsyncSession,
    uid: int,
    access: PersonalAccess,
    *,
    revision: str | None = None,
    changes: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """调用方写入前持有插件设置锁。只取已审核的列值，不触发网页表单的密钥处理。"""
    pid = access.plugin_id
    fields = _reviewed(get_loaded_plugins().plugins[pid])
    if not fields or not access.enabled:
        raise NotFoundError("请在网页管理此插件")
    if changes is not None and (not changes or not changes.keys() <= fields.keys()):
        raise InvalidPayloadError("仅支持已列出的普通设置")
    table = UserPluginSetting
    rows = await session.execute(
        select(table.key, table.value).where(
            table.user_id == uid, table.plugin_id == pid, table.key.in_(fields)
        )
    )
    stored = dict(rows.tuples().all())
    values = {key: _checked(d, stored.get(key, d.default)) for key, d in fields.items()}
    if changes is not None:
        if revision != _digest(access.revision, values):
            raise ConflictError("设置已变化，请重新读取")
        checked = {key: _checked(fields[key], value) for key, value in changes.items()}
        for key, value in checked.items():
            stmt = insert(table).values(
                user_id=uid, plugin_id=pid, key=key, value=value, updated_at=get_clock().now()
            )
            await session.execute(
                stmt.on_conflict_do_update(
                    index_elements=["user_id", "plugin_id", "key"],
                    set_={"value": stmt.excluded.value, "updated_at": stmt.excluded.updated_at},
                )
            )
            values[key] = value
    return {
        "plugin_id": pid,
        "revision": _digest(access.revision, values),
        "values": values,
        "fields": {
            key: {
                "type": d.type.value,
                "choices": d.choices,
                "minimum": d.minimum,
                "maximum": d.maximum,
            }
            for key, d in fields.items()
        },
    }
