"""提醒设置、模板渲染与幂等 outbox 写入服务。"""

from __future__ import annotations

import re
import uuid
from collections.abc import Mapping, Sequence

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import get_clock
from meridian.core.errors import InvalidPayloadError
from meridian.core.logging import get_logger
from meridian.db.models.reminder_notification import ReminderNotification, ReminderProviderDelivery
from meridian.db.models.user_reminder_setting import UserReminderSetting
from meridian.domain.reminders.registry import (
    DIRECT_PLUGIN_PREFIX,
    DIRECT_REMINDER_TYPE,
    ReminderProvider,
    ReminderType,
    registered_reminder_providers,
    registered_reminder_types,
)
from meridian.domain.reminders.templates import (
    ReminderTemplateError,
    render_template,
    validate_template,
)

log = get_logger(__name__)

_ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")
_MAX_TITLE_LENGTH = 4_096
_MAX_BODY_LENGTH = 10_000


class ReminderService:
    """提供提醒设置查询、类型触发和插件直接发送能力。"""

    async def get_settings(self, session: AsyncSession, user_id: int) -> dict[str, object]:
        """返回已登记提醒类型及提供商的用户配置。"""
        config = await self._read_config(session, user_id)
        providers_config = _mapping(config.get("providers", {}), "providers")
        types_config = _mapping(config.get("types", {}), "types")
        providers = registered_reminder_providers()
        types = registered_reminder_types()
        return {
            "providers": [
                {
                    "id": item.id,
                    "name": item.name,
                    "description": item.description,
                    "enabled": _provider_enabled(item, providers_config),
                }
                for item in providers.values()
            ],
            "types": [
                _type_settings_out(item, types_config.get(item.id)) for item in types.values()
            ],
        }

    async def patch_settings(
        self,
        session: AsyncSession,
        user_id: int,
        *,
        providers: Sequence[Mapping[str, object]],
        types: Sequence[Mapping[str, object]],
    ) -> dict[str, object]:
        """合并提醒设置，保留当前未登记的插件配置。"""
        ensure_row = insert(UserReminderSetting).values(user_id=user_id, config={})
        await session.execute(
            ensure_row.on_conflict_do_nothing(index_elements=[UserReminderSetting.user_id])
        )
        row = await session.scalar(
            select(UserReminderSetting)
            .where(UserReminderSetting.user_id == user_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if row is None:
            raise RuntimeError("创建用户提醒配置行后未能重新读取")
        config = _copy_config(row.config)
        providers_config = _mapping(config.setdefault("providers", {}), "providers")
        types_config = _mapping(config.setdefault("types", {}), "types")
        type_registry = registered_reminder_types()

        for item in providers:
            provider_id = _required_id(item, "id")
            enabled = item.get("enabled")
            if not isinstance(enabled, bool):
                raise InvalidPayloadError("提供商 enabled 必须是布尔值", provider_id=provider_id)
            providers_config[provider_id] = enabled

        for item in types:
            type_id = _required_id(item, "id")
            current = _copy_dict(types_config.get(type_id, {}))
            definition = type_registry.get(type_id)
            for key in ("enabled", "title_template", "body_template", "provider_ids"):
                if key not in item:
                    continue
                value = item[key]
                if key == "enabled":
                    if not isinstance(value, bool):
                        raise InvalidPayloadError("提醒类型 enabled 必须是布尔值", type_id=type_id)
                    current[key] = value
                elif key in {"title_template", "body_template"}:
                    if not isinstance(value, str) or len(value) > 4_096:
                        raise InvalidPayloadError(
                            f"提醒类型 {key} 长度不能超过 4096", type_id=type_id
                        )
                    current[key] = value
                else:
                    current[key] = _provider_ids(value, type_id)
            if definition is not None:
                self._validate_type_config(definition, current)
            types_config[type_id] = current

        config["providers"] = providers_config
        config["types"] = types_config
        row.config = config
        row.updated_at = get_clock().now()
        await session.flush()
        log.info(
            "meridian.reminders.settings_updated",
            user_id=user_id,
            provider_count=len(providers),
            type_count=len(types),
        )
        return await self.get_settings(session, user_id)

    async def trigger(
        self,
        session: AsyncSession,
        user_id: int,
        type_id: str,
        variables: Mapping[str, object],
        *,
        event_key: str | None = None,
        tag: str | None = None,
    ) -> int | None:
        """按用户类型设置渲染并幂等写入提醒 outbox。"""
        definition = registered_reminder_types().get(type_id)
        if definition is None:
            raise InvalidPayloadError("未登记提醒类型", type_id=type_id)
        if not await _owner_plugin_is_active(session, user_id, definition.owner_plugin_id):
            return None
        config = await self._read_config(session, user_id)
        providers_config = _mapping(config.get("providers", {}), "providers")
        types_config = _mapping(config.get("types", {}), "types")
        type_config = types_config.get(type_id)
        enabled, title_template, body_template, provider_ids = _resolve_type(
            definition, type_config
        )
        if not enabled:
            return None
        variable_names = [item.name for item in definition.variables]
        title = render_template(
            title_template,
            variables,
            allowed_variables=variable_names,
        )
        body = render_template(
            body_template,
            variables,
            allowed_variables=variable_names,
        )
        return await self._enqueue(
            session,
            user_id,
            event_key=event_key if event_key is not None else str(uuid.uuid4()),
            type_id=type_id,
            title=title,
            body=body,
            tag=tag,
            provider_ids=await self._selected_type_providers(
                session, user_id, provider_ids, providers_config, registered_reminder_providers()
            ),
        )

    async def send_direct(
        self,
        session: AsyncSession,
        user_id: int,
        title: str,
        body: str,
        *,
        source_plugin_id: str | None = None,
        tag: str | None = None,
        event_key: str | None = None,
    ) -> int | None:
        """直接使用宿主提醒内容并转发到用户全局启用的提供商。"""
        if not isinstance(title, str) or not title or len(title) > _MAX_TITLE_LENGTH:
            raise InvalidPayloadError(f"提醒标题必须为 1 到 {_MAX_TITLE_LENGTH} 个字符")
        if not isinstance(body, str) or len(body) > _MAX_BODY_LENGTH:
            raise InvalidPayloadError(f"提醒正文不能超过 {_MAX_BODY_LENGTH} 个字符")
        if tag is not None and (not isinstance(tag, str) or len(tag) > 512):
            raise InvalidPayloadError("提醒 tag 不能超过 512 个字符")
        return await self._enqueue(
            session,
            user_id,
            event_key=event_key if event_key is not None else str(uuid.uuid4()),
            type_id=(
                DIRECT_REMINDER_TYPE
                if source_plugin_id is None
                else f"{DIRECT_PLUGIN_PREFIX}{source_plugin_id}"
            ),
            title=title,
            body=body,
            tag=tag,
            provider_ids=await self._enabled_provider_ids(session, user_id),
        )

    async def send_test(self, session: AsyncSession, user_id: int) -> int:
        """向当前用户已启用的提醒提供商排入一条测试提醒。"""
        provider_ids = await self._enabled_provider_ids(session, user_id)
        if not provider_ids:
            raise InvalidPayloadError("请先启用一个可用的提醒提供商")
        notification_id = await self._enqueue(
            session,
            user_id,
            event_key=f"test:{uuid.uuid4()}",
            type_id=DIRECT_REMINDER_TYPE,
            title="Meridian 测试提醒",
            body="这是一条来自 Meridian 的测试提醒。",
            tag="meridian-test-reminder",
            provider_ids=provider_ids,
        )
        if notification_id is None:
            raise RuntimeError("测试提醒使用唯一事件键，但提醒队列未创建记录")
        return notification_id

    async def _enabled_provider_ids(self, session: AsyncSession, user_id: int) -> list[str]:
        """返回当前用户和管理员均已启用的提醒提供商。"""
        config = await self._read_config(session, user_id)
        providers_config = _mapping(config.get("providers", {}), "providers")
        providers = registered_reminder_providers()
        return await self._selected_type_providers(
            session, user_id, tuple(providers), providers_config, providers
        )

    async def type_enabled(
        self,
        session: AsyncSession,
        user_id: int,
        type_id: str,
    ) -> bool:
        """检查提醒类型是否登记、插件启用且用户未禁用。"""
        definition = registered_reminder_types().get(type_id)
        if definition is None:
            return False
        if not await _owner_plugin_is_active(session, user_id, definition.owner_plugin_id):
            return False
        config = await self._read_config(session, user_id)
        types_config = _mapping(config.get("types", {}), "types")
        enabled, _, _, _ = _resolve_type(definition, types_config.get(type_id))
        return enabled

    async def _enqueue(
        self,
        session: AsyncSession,
        user_id: int,
        *,
        event_key: str,
        type_id: str,
        title: str,
        body: str,
        tag: str | None,
        provider_ids: Sequence[str],
    ) -> int | None:
        """原子写入提醒事件和逐提供商 outbox 项。"""
        if not isinstance(event_key, str) or not event_key or len(event_key) > 1_024:
            raise InvalidPayloadError("提醒 event_key 必须为 1 到 1024 个字符")
        if not isinstance(title, str) or not title or len(title) > _MAX_TITLE_LENGTH:
            raise InvalidPayloadError(f"提醒标题必须为 1 到 {_MAX_TITLE_LENGTH} 个字符")
        if not isinstance(body, str) or len(body) > _MAX_BODY_LENGTH:
            raise InvalidPayloadError(f"提醒正文不能超过 {_MAX_BODY_LENGTH} 个字符")
        if tag is not None and (not isinstance(tag, str) or len(tag) > 512):
            raise InvalidPayloadError("提醒 tag 不能超过 512 个字符")

        statement = (
            insert(ReminderNotification)
            .values(
                user_id=user_id,
                event_key=event_key,
                type=type_id,
                title=title,
                body=body,
                tag=tag,
            )
            .on_conflict_do_nothing(
                index_elements=[ReminderNotification.user_id, ReminderNotification.event_key]
            )
            .returning(ReminderNotification.id)
        )
        notification_id = (await session.execute(statement)).scalar_one_or_none()
        if notification_id is None:
            return None
        for provider_id in dict.fromkeys(provider_ids):
            session.add(
                ReminderProviderDelivery(
                    notification_id=notification_id,
                    provider_id=provider_id,
                )
            )
        await session.flush()
        return notification_id

    @staticmethod
    async def _selected_type_providers(
        session: AsyncSession,
        user_id: int,
        provider_ids: Sequence[str],
        providers_config: Mapping[str, object],
        provider_registry: Mapping[str, ReminderProvider],
    ) -> list[str]:
        """将类型路由与用户提供商开关、当前用户的插件启用状态求交集。"""
        return [
            provider_id
            for provider_id in dict.fromkeys(provider_ids)
            if (provider := provider_registry.get(provider_id)) is not None
            and _provider_enabled(provider, providers_config)
            and await _owner_plugin_is_active(session, user_id, provider.owner_plugin_id)
        ]

    @staticmethod
    def _validate_type_config(definition: ReminderType, config: Mapping[str, object]) -> None:
        """校验类型模板只引用已声明变量。"""
        names = [item.name for item in definition.variables]
        for key, default in (
            ("title_template", definition.title_template),
            ("body_template", definition.body_template),
        ):
            value = config.get(key, default)
            if not isinstance(value, str):
                raise InvalidPayloadError(f"提醒类型 {key} 必须是字符串", type_id=definition.id)
            try:
                validate_template(value, allowed_variables=names)
            except ReminderTemplateError as exc:
                raise InvalidPayloadError(
                    f"提醒类型 {definition.id} 的 {key} 无效：{exc}", type_id=definition.id
                ) from exc

    @staticmethod
    async def _read_config(session: AsyncSession, user_id: int) -> dict[str, object]:
        """读取并复制用户提醒 JSON，确保修改不会污染 ORM 快照。"""
        row = await session.scalar(
            select(UserReminderSetting)
            .where(UserReminderSetting.user_id == user_id)
            .execution_options(populate_existing=True)
        )
        return _copy_config(row.config if row is not None else {})


def _type_settings_out(
    definition: ReminderType,
    value: object,
) -> dict[str, object]:
    """把注册描述符和用户配置合并为 API 项。"""
    enabled, title_template, body_template, provider_ids = _resolve_type(definition, value)
    return {
        "id": definition.id,
        "name": definition.name,
        "description": definition.description,
        "enabled": enabled,
        "title_template": title_template,
        "body_template": body_template,
        "variables": [
            {"name": item.name, "description": item.description} for item in definition.variables
        ],
        "provider_ids": list(provider_ids),
    }


def _resolve_type(
    definition: ReminderType,
    value: object,
) -> tuple[bool, str, str, tuple[str, ...]]:
    """用持久配置覆盖类型默认开关、模板与路由。"""
    config = {} if value is None else _copy_dict(value)
    enabled = config.get("enabled", definition.enabled_by_default)
    title_template = config.get("title_template", definition.title_template)
    body_template = config.get("body_template", definition.body_template)
    provider_ids = config.get("provider_ids", list(definition.provider_ids_by_default))
    if not isinstance(enabled, bool):
        raise RuntimeError(f"提醒类型 {definition.id} 的 enabled 配置格式损坏")
    if not isinstance(title_template, str) or not isinstance(body_template, str):
        raise RuntimeError(f"提醒类型 {definition.id} 的模板配置格式损坏")
    if not isinstance(provider_ids, list) or any(
        not isinstance(item, str) for item in provider_ids
    ):
        raise RuntimeError(f"提醒类型 {definition.id} 的提供商配置格式损坏")
    return enabled, title_template, body_template, tuple(provider_ids)


def _provider_enabled(provider: ReminderProvider, config: Mapping[str, object]) -> bool:
    """解析提供商全局启用开关。"""
    value = config.get(provider.id, provider.enabled_by_default)
    if not isinstance(value, bool):
        raise RuntimeError(f"提醒提供商 {provider.id} 的 enabled 配置格式损坏")
    return value


async def _owner_plugin_is_active(
    session: AsyncSession, user_id: int, owner_plugin_id: str | None
) -> bool:
    """判断用户可否使用提醒类型或提供商所属的插件。"""
    if owner_plugin_id is None:
        return True
    from meridian.domain.plugin_settings.service import PluginSettingsService

    return await PluginSettingsService().is_user_enabled(session, owner_plugin_id, user_id)


def _mapping(value: object, name: str) -> dict[str, object]:
    """验证设置 JSON 对象并返回可变副本。"""
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise RuntimeError(f"提醒设置 {name} 必须是字符串键对象")
    return value


def _copy_dict(value: object) -> dict[str, object]:
    """复制普通 JSON 字典。"""
    if not isinstance(value, dict):
        raise RuntimeError("用户提醒配置子项必须是 JSON 对象")
    return {str(key): item for key, item in value.items() if isinstance(key, str)}


def _copy_config(value: object) -> dict[str, object]:
    """复制完整提醒配置并保留未知插件条目。"""
    if not isinstance(value, dict):
        raise RuntimeError("用户提醒配置不是 JSON 对象")
    result = {str(key): item for key, item in value.items() if isinstance(key, str)}
    result["providers"] = _copy_dict(result.get("providers", {}))
    result["types"] = _copy_dict(result.get("types", {}))
    return result


def _required_id(item: Mapping[str, object], key: str) -> str:
    """读取经过格式检查的设置条目 id。"""
    value = item.get(key)
    if not isinstance(value, str) or _ID_RE.fullmatch(value) is None:
        raise InvalidPayloadError(f"提醒设置 {key} 必须匹配 ^[a-z][a-z0-9_]*$")
    return value


def _provider_ids(value: object, type_id: str) -> list[str]:
    """检查提醒类型的提供商列表，同时允许暂未加载的插件 id。"""
    if not isinstance(value, list) or len(value) > 100:
        raise InvalidPayloadError(
            f"提醒类型 {type_id} 的 provider_ids 必须是最多 100 项的列表",
            type_id=type_id,
        )
    result: list[str] = []
    for provider_id in value:
        if not isinstance(provider_id, str) or _ID_RE.fullmatch(provider_id) is None:
            raise InvalidPayloadError("提醒类型含非法提供商 id", type_id=type_id)
        if provider_id not in result:
            result.append(provider_id)
    return result
