"""插件登记收集器。本模块只 append，不挂 FastAPI / MCP / 调度器。"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter

from meridian.core.job_registry import JobDescriptor
from meridian.core.settings_registry import (
    SettingDescriptor,
    SettingsRegistryError,
    SettingType,
    validate_setting_descriptor,
)
from meridian.domain.reminders.registry import (
    ReminderProvider,
    ReminderProviderSender,
    ReminderType,
    ReminderVariable,
    validate_reminder_provider,
    validate_reminder_type,
)
from meridian.plugins.errors import PluginLoadError
from meridian.plugins.manifest import PLUGIN_ID_RE, PluginInfo
from meridian.plugins.names import is_plugin_kind_for, plugin_kind_prefix
from meridian.plugins.sync_items import (
    SYNC_ITEM_NAME_RE,
    SyncItemReader,
    SyncItemRegistration,
    validate_sync_item,
)

if TYPE_CHECKING:
    from meridian.domain.app_settings.runtime import RuntimeSettings
    from meridian.plugins.sdk import PluginHost

JobHandler = Callable[..., Awaitable[Any]]
SearchQuery = Callable[..., Awaitable[Any]] | Callable[..., Any]
UserSettingsFactory = Callable[[], Iterable[SettingDescriptor]]
_API_PERMISSION_KEY_RE = re.compile(r"^[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*$")


@dataclass(frozen=True, slots=True, kw_only=True)
class JobRegistration:
    descriptor: JobDescriptor
    handler: JobHandler


@dataclass(frozen=True, slots=True, kw_only=True)
class McpToolRegistration:
    name: str
    handler: Callable[..., Any]
    description: str = ""
    write: bool = True


@dataclass(frozen=True, slots=True, kw_only=True)
class SearchKindRegistration:
    kind: str
    query: SearchQuery


@dataclass(frozen=True, slots=True, kw_only=True)
class PluginApiPermission:
    """插件可申请的外部 API 权限描述。"""

    plugin_id: str
    key: str
    title: str
    description: str

    @property
    def scope(self) -> str:
        """返回带插件命名空间的权限标识。"""
        return f"{self.plugin_id}.{self.key}"


class PluginContext:
    """单个插件在 ``register(ctx)`` 里用的收集器。"""

    def __init__(self, info: PluginInfo) -> None:
        self.info = info
        self.v2_scopes: frozenset[str] = frozenset()
        self.admin_settings: list[SettingDescriptor] = []
        self.user_settings: list[SettingDescriptor] = []
        self.user_settings_factories: list[UserSettingsFactory] = []
        self.user_enabled_by_default = True
        self.user_sync: Callable[..., Awaitable[dict[str, int]]] | None = None
        self.jobs: list[JobRegistration] = []
        self.routers: list[APIRouter] = []
        self.api_permissions: list[PluginApiPermission] = []
        self.mcp_revision = ""
        self.mcp_tools: list[McpToolRegistration] = []
        self.search_kinds: list[SearchKindRegistration] = []
        self.live_kinds: list[str] = []
        self.sync_items: list[SyncItemRegistration] = []
        self.reminder_types: list[ReminderType] = []
        self.reminder_providers: list[ReminderProvider] = []

    def register_user_sync(self, callback: Callable[..., Awaitable[dict[str, int]]]) -> None:
        """登记当前用户的同步操作，参数为事务、用户上下文和运行配置。"""
        if self.user_sync is not None or not callable(callback):
            raise PluginLoadError("用户同步回调无效或重复", plugin_id=self.info.id)
        self.user_sync = callback

    def register_admin_setting(self, descriptor: SettingDescriptor) -> None:
        _validate_plugin_setting_key(descriptor.key, reserved_enabled=True)
        _validate_plugin_setting_descriptor(descriptor, self.info.id)
        self.admin_settings.append(descriptor)

    def register_user_setting(self, descriptor: SettingDescriptor) -> None:
        _validate_plugin_setting_key(descriptor.key, reserved_enabled=False)
        _validate_plugin_setting_descriptor(descriptor, self.info.id)
        self.user_settings.append(descriptor)

    def set_user_enabled_default(self, enabled: bool) -> None:
        """声明没有用户覆盖值时的启用状态。已有插件默认启用。"""
        if not isinstance(enabled, bool):
            raise PluginLoadError("插件用户启用默认值必须为布尔值", plugin_id=self.info.id)
        self.user_enabled_by_default = enabled

    def register_user_settings_factory(self, factory: UserSettingsFactory) -> None:
        """登记在所有插件完成注册后生成用户设置的工厂。"""
        if not callable(factory):
            raise PluginLoadError("用户设置工厂必须可调用", plugin_id=self.info.id)
        self.user_settings_factories.append(factory)

    def resolve_user_settings(self) -> None:
        """在插件加载完成后生成并校验动态用户设置。"""
        setting_keys = {descriptor.key for descriptor in self.user_settings}
        factories = tuple(self.user_settings_factories)
        self.user_settings_factories.clear()
        for factory in factories:
            try:
                descriptors = factory()
                for descriptor in descriptors:
                    if not isinstance(descriptor, SettingDescriptor):
                        raise PluginLoadError(
                            "用户设置工厂只能返回 SettingDescriptor",
                            plugin_id=self.info.id,
                        )
                    _validate_plugin_setting_key(descriptor.key, reserved_enabled=False)
                    _validate_plugin_setting_descriptor(descriptor, self.info.id)
                    if descriptor.key in setting_keys:
                        raise PluginLoadError(
                            f"插件用户设置键重复：{descriptor.key}",
                            plugin_id=self.info.id,
                        )
                    setting_keys.add(descriptor.key)
                    self.user_settings.append(descriptor)
            except PluginLoadError:
                raise
            except Exception as exc:
                raise PluginLoadError(
                    f"插件 {self.info.id} 的用户设置工厂执行失败：{exc}",
                    plugin_id=self.info.id,
                ) from exc
        validate_visible_when_references(self.user_settings, self.info.id)

    def register_job(self, descriptor: JobDescriptor, handler: JobHandler) -> None:
        self.jobs.append(JobRegistration(descriptor=descriptor, handler=handler))

    def register_router(self, router: APIRouter) -> None:
        self.routers.append(router)

    def register_api_permission(
        self,
        *,
        key: str,
        title: str,
        description: str,
    ) -> PluginApiPermission:
        """登记外部 API 可申请的权限；实际授权由宿主管理。"""
        if _API_PERMISSION_KEY_RE.fullmatch(key) is None:
            raise PluginLoadError(
                "API 权限键必须匹配 ^[a-z][a-z0-9_]*(\\.[a-z][a-z0-9_]*)*$",
                plugin_id=self.info.id,
            )
        if not title.strip() or not description.strip():
            raise PluginLoadError("API 权限标题和说明不能为空", plugin_id=self.info.id)
        if any(item.key == key for item in self.api_permissions):
            raise PluginLoadError(f"重复 API 权限 {key}", plugin_id=self.info.id)
        permission = PluginApiPermission(
            plugin_id=self.info.id,
            key=key,
            title=title.strip(),
            description=description.strip(),
        )
        self.api_permissions.append(permission)
        return permission

    def register_mcp_tool(
        self,
        name: str,
        handler: Callable[..., Any],
        *,
        description: str = "",
        write: bool = True,
    ) -> None:
        self.mcp_tools.append(
            McpToolRegistration(name=name, handler=handler, description=description, write=write)
        )

    def register_search_kind(self, kind: str, query: SearchQuery) -> None:
        _require_plugin_kind(kind, self.info.id)
        if any(item.kind == kind for item in self.search_kinds):
            raise PluginLoadError(f"重复 search kind {kind}", plugin_id=self.info.id)
        self.search_kinds.append(SearchKindRegistration(kind=kind, query=query))

    def register_live_kind(self, kind: str) -> None:
        _require_plugin_kind(kind, self.info.id)
        if kind in self.live_kinds:
            raise PluginLoadError(f"重复 live kind {kind}", plugin_id=self.info.id)
        self.live_kinds.append(kind)

    def register_sync_item(
        self,
        name: str,
        *,
        title: str,
        description: str,
        reader: SyncItemReader,
        live_kinds: tuple[str, ...] = (),
    ) -> SyncItemRegistration:
        """登记供同步客户端读取的用户级数据项。"""
        if SYNC_ITEM_NAME_RE.fullmatch(name) is None:
            raise PluginLoadError(
                "同步数据项名称必须匹配 ^[a-z][a-z0-9_]{0,63}$",
                plugin_id=self.info.id,
            )
        for kind in live_kinds:
            _require_plugin_kind(kind, self.info.id)
            if kind not in self.live_kinds:
                self.register_live_kind(kind)
        definition = SyncItemRegistration(
            id=f"plugin_{self.info.id}_{name}",
            name=title,
            description=description,
            reader=reader,
            owner_plugin_id=self.info.id,
            live_kinds=tuple(live_kinds),
        )
        try:
            validate_sync_item(definition)
        except ValueError as exc:
            raise PluginLoadError(str(exc), plugin_id=self.info.id) from exc
        if any(item.id == definition.id for item in self.sync_items):
            raise PluginLoadError(
                f"重复同步数据项 {definition.id}",
                plugin_id=self.info.id,
            )
        self.sync_items.append(definition)
        return definition

    def register_reminder_type(
        self,
        name: str,
        *,
        title: str,
        description: str,
        variables: tuple[ReminderVariable, ...],
        title_template: str,
        body_template: str,
        enabled_by_default: bool = True,
        provider_ids_by_default: tuple[str, ...] = ("browser",),
    ) -> ReminderType:
        """登记插件提醒类型；最终 id 自动带有插件命名空间。"""
        if PLUGIN_ID_RE.fullmatch(name) is None:
            raise PluginLoadError(
                "提醒类型名称必须匹配 ^[a-z][a-z0-9_]*$",
                plugin_id=self.info.id,
            )
        definition = ReminderType(
            id=f"plugin_{self.info.id}_{name}",
            name=title,
            description=description,
            variables=variables,
            title_template=title_template,
            body_template=body_template,
            owner_plugin_id=self.info.id,
            enabled_by_default=enabled_by_default,
            provider_ids_by_default=provider_ids_by_default,
        )
        try:
            validate_reminder_type(definition)
        except ValueError as exc:
            raise PluginLoadError(str(exc), plugin_id=self.info.id) from exc
        if any(item.id == definition.id for item in self.reminder_types):
            raise PluginLoadError(f"重复 reminder type {definition.id}", plugin_id=self.info.id)
        self.reminder_types.append(definition)
        return definition

    def register_reminder_provider(
        self,
        name: str,
        *,
        title: str,
        description: str,
        sender: ReminderProviderSender,
        enabled_by_default: bool = False,
    ) -> ReminderProvider:
        """登记插件提醒提供商；最终 id 自动带有插件命名空间。"""
        if PLUGIN_ID_RE.fullmatch(name) is None:
            raise PluginLoadError(
                "提醒提供商名称必须匹配 ^[a-z][a-z0-9_]*$",
                plugin_id=self.info.id,
            )
        definition = ReminderProvider(
            id=f"plugin_{self.info.id}_{name}",
            name=title,
            description=description,
            sender=sender,
            owner_plugin_id=self.info.id,
            enabled_by_default=enabled_by_default,
        )
        try:
            validate_reminder_provider(definition)
        except ValueError as exc:
            raise PluginLoadError(str(exc), plugin_id=self.info.id) from exc
        if any(item.id == definition.id for item in self.reminder_providers):
            raise PluginLoadError(f"重复 reminder provider {definition.id}", plugin_id=self.info.id)
        self.reminder_providers.append(definition)
        return definition

    def is_enabled(self) -> bool:
        return plugin_is_enabled(self.info.id)

    def host(self, runtime: RuntimeSettings) -> PluginHost:
        """按本次 runtime 组装 SDK。不要把返回值存到 Context 上。"""
        from meridian.plugins.sdk import PluginHost

        return PluginHost(self.info.id, runtime)


_ENABLED_OVERRIDE: dict[str, bool] = {}
_ENABLED_CACHE: dict[str, bool] = {}
_SETTING_NAME_RE = PLUGIN_ID_RE
_RESERVED_ADMIN_KEYS = frozenset({"enabled"})


def _validate_plugin_setting_descriptor(descriptor: SettingDescriptor, plugin_id: str) -> None:
    try:
        validate_setting_descriptor(descriptor)
    except SettingsRegistryError as exc:
        raise PluginLoadError(str(exc), plugin_id=plugin_id) from exc


def _validate_plugin_setting_key(key: str, *, reserved_enabled: bool) -> None:
    if _SETTING_NAME_RE.fullmatch(key) is None:
        raise PluginLoadError(f"插件设置键 {key!r} 必须匹配 ^[a-z][a-z0-9_]*$（单节，不含点）")
    if reserved_enabled and key in _RESERVED_ADMIN_KEYS:
        raise PluginLoadError("enabled 是宿主字段，插件不要登记同名管理侧设置")


def _require_plugin_kind(kind: str, plugin_id: str) -> None:
    if is_plugin_kind_for(kind, plugin_id):
        return
    prefix = plugin_kind_prefix(plugin_id)
    raise PluginLoadError(
        f"插件 kind {kind!r} 必须匹配 {prefix}<name>（name 为 ^[a-z][a-z0-9_]*$）",
        plugin_id=plugin_id,
    )


def validate_visible_when_references(settings: list[SettingDescriptor], plugin_id: str) -> None:
    """校验 visible_when_key 指向同列表中的另一 bool/int/str 描述符。"""
    descriptors = {item.key: item for item in settings}
    for descriptor in settings:
        if descriptor.visible_when_key is None:
            continue
        if descriptor.visible_when_key == descriptor.key:
            raise PluginLoadError(
                f"{descriptor.key} 的 visible_when_key 不能指向自身",
                plugin_id=plugin_id,
            )
        controller = descriptors.get(descriptor.visible_when_key)
        if controller is None:
            raise PluginLoadError(
                f"{descriptor.key} 的 visible_when_key {descriptor.visible_when_key!r} 不存在",
                plugin_id=plugin_id,
            )
        if controller.type not in (SettingType.BOOL, SettingType.INT, SettingType.STR):
            raise PluginLoadError(
                f"{descriptor.key} 的 visible_when_key 指向类型 {controller.type}，"
                f"必须是 bool/int/str 之一",
                plugin_id=plugin_id,
            )


def plugin_is_enabled(plugin_id: str) -> bool:
    """启用旗标：测试覆盖优先，否则读 hydrate/写入后的缓存，默认 True。"""
    if plugin_id in _ENABLED_OVERRIDE:
        return _ENABLED_OVERRIDE[plugin_id]
    return _ENABLED_CACHE.get(plugin_id, True)


def remember_plugin_enabled(plugin_id: str, enabled: bool) -> None:
    _ENABLED_CACHE[plugin_id] = enabled


def clear_plugin_enabled_cache() -> None:
    _ENABLED_CACHE.clear()


def set_plugin_enabled_override(plugin_id: str, enabled: bool) -> None:
    _ENABLED_OVERRIDE[plugin_id] = enabled


def clear_plugin_enabled_overrides() -> None:
    _ENABLED_OVERRIDE.clear()


_SCHEDULE_CACHE: dict[str, int] = {}


def _schedule_cache_key(plugin_id: str, name: str) -> str:
    return f"plugin.{plugin_id}.{name}"


def remember_plugin_schedule(plugin_id: str, name: str, value: int) -> None:
    _SCHEDULE_CACHE[_schedule_cache_key(plugin_id, name)] = value


def plugin_schedule_int(plugin_id: str, name: str) -> int | None:
    return _SCHEDULE_CACHE.get(_schedule_cache_key(plugin_id, name))


def clear_plugin_schedule_cache() -> None:
    _SCHEDULE_CACHE.clear()


@dataclass
class LoadedPlugin:
    info: PluginInfo
    context: PluginContext
    module: Any


@dataclass
class PluginRegistry:
    plugins: dict[str, LoadedPlugin] = field(default_factory=dict)
    recovering: bool = False
    unavailable: dict[str, str] = field(default_factory=dict)

    def add(self, loaded: LoadedPlugin) -> None:
        plugin_id = loaded.info.id
        if plugin_id in self.plugins:
            from meridian.plugins.errors import PluginLoadError

            raise PluginLoadError(f"重复插件 id {plugin_id}", plugin_id=plugin_id)
        self.plugins[plugin_id] = loaded

    def get(self, plugin_id: str) -> LoadedPlugin | None:
        return self.plugins.get(plugin_id)

    def ids(self) -> list[str]:
        return sorted(self.plugins)
