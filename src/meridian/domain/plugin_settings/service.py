"""插件设置：管理侧走 app_settings 前缀键，用户侧走 user_plugin_settings。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import cast

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import get_clock
from meridian.core.errors import InvalidSettingError, NotFoundError, UnknownSettingError
from meridian.core.settings_registry import (
    OnChange,
    SettingDescriptor,
    SettingType,
    SettingValue,
    coerce_descriptor,
)
from meridian.db.models.app_settings import AppSetting
from meridian.db.models.user_plugin_setting import UserPluginSetting
from meridian.plugins.context import LoadedPlugin, remember_plugin_enabled
from meridian.plugins.loader import get_loaded_plugins
from meridian.plugins.manifest import PluginOrigin

ENABLED_NAME = "enabled"

ENABLED_DESCRIPTOR = SettingDescriptor(
    key=ENABLED_NAME,
    type=SettingType.BOOL,
    default=True,
    description="是否启用此插件",
    on_change=OnChange.NONE,
)


def storage_key(plugin_id: str, name: str) -> str:
    return f"plugin.{plugin_id}.{name}"


@dataclass(frozen=True, slots=True, kw_only=True)
class PluginSettingEntry:
    key: str
    value: SettingValue
    default: SettingValue
    type: SettingType
    overridden: bool
    description: str
    notes: str
    minimum: int | None
    maximum: int | None
    choices: tuple[str, ...] | None
    secret: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class PluginSummary:
    id: str
    name: str
    version: str
    origin: PluginOrigin
    enabled: bool
    has_user_settings: bool
    has_admin_settings: bool


class PluginSettingsService:
    def _loaded(self, plugin_id: str) -> LoadedPlugin:
        loaded = get_loaded_plugins().get(plugin_id)
        if loaded is None:
            raise NotFoundError("插件不存在")
        return loaded

    def summaries(self, *, user_visible: bool = False) -> list[PluginSummary]:
        items: list[PluginSummary] = []
        for plugin_id in get_loaded_plugins().ids():
            loaded = get_loaded_plugins().get(plugin_id)
            if loaded is None:
                continue
            enabled = loaded.context.is_enabled()
            has_user = bool(loaded.context.user_settings)
            has_admin = True  # 宿主至少有 enabled
            if user_visible and (not enabled or not has_user):
                continue
            items.append(
                PluginSummary(
                    id=loaded.info.id,
                    name=loaded.info.name,
                    version=loaded.info.version,
                    origin=loaded.info.origin,
                    enabled=enabled,
                    has_user_settings=has_user,
                    has_admin_settings=has_admin,
                )
            )
        return items

    def admin_descriptors(self, plugin_id: str) -> list[SettingDescriptor]:
        loaded = self._loaded(plugin_id)
        return [ENABLED_DESCRIPTOR, *loaded.context.admin_settings]

    def user_descriptors(self, plugin_id: str) -> list[SettingDescriptor]:
        return list(self._loaded(plugin_id).context.user_settings)

    def _descriptor_map(self, descriptors: list[SettingDescriptor]) -> dict[str, SettingDescriptor]:
        return {item.key: item for item in descriptors}

    async def hydrate_enabled(self, session: AsyncSession) -> None:
        for plugin_id in get_loaded_plugins().ids():
            key = storage_key(plugin_id, ENABLED_NAME)
            row = await session.get(AppSetting, key)
            if row is None:
                remember_plugin_enabled(plugin_id, True)
            else:
                remember_plugin_enabled(plugin_id, bool(row.value))

    async def list_admin(self, session: AsyncSession, plugin_id: str) -> list[PluginSettingEntry]:
        descriptors = self.admin_descriptors(plugin_id)
        stored = await self._load_admin_stored(session, plugin_id)
        return [self._entry(descriptor, stored.get(descriptor.key)) for descriptor in descriptors]

    async def patch_admin(
        self,
        session: AsyncSession,
        plugin_id: str,
        items: list[tuple[str, object | None, bool]],
        *,
        actor_id: int | None,
    ) -> list[PluginSettingEntry]:
        descriptors = self._descriptor_map(self.admin_descriptors(plugin_id))
        now = get_clock().now()
        for key, value, unset in items:
            descriptor = descriptors.get(key)
            if descriptor is None:
                raise UnknownSettingError(f"未知插件设置 {key}")
            full = storage_key(plugin_id, descriptor.key)
            row = await session.get(AppSetting, full)
            if unset:
                if row is not None:
                    await session.delete(row)
                if descriptor.key == ENABLED_NAME:
                    remember_plugin_enabled(plugin_id, bool(descriptor.default))
                continue
            coerced = coerce_descriptor(descriptor, value)
            if row is None:
                session.add(
                    AppSetting(
                        key=full,
                        value=coerced,
                        updated_at=now,
                        updated_by=actor_id,
                    )
                )
            else:
                row.value = coerced
                row.updated_at = now
                row.updated_by = actor_id
            if descriptor.key == ENABLED_NAME:
                remember_plugin_enabled(plugin_id, bool(coerced))
        return await self.list_admin(session, plugin_id)

    async def list_user(
        self,
        session: AsyncSession,
        plugin_id: str,
        *,
        user_id: int,
    ) -> list[PluginSettingEntry]:
        loaded = self._loaded(plugin_id)
        if not loaded.context.is_enabled() or not loaded.context.user_settings:
            raise NotFoundError("插件不存在")
        stored = await self._load_user_stored(session, plugin_id, user_id)
        return [
            self._entry(descriptor, stored.get(descriptor.key))
            for descriptor in loaded.context.user_settings
        ]

    async def patch_user(
        self,
        session: AsyncSession,
        plugin_id: str,
        items: list[tuple[str, object | None, bool]],
        *,
        user_id: int,
    ) -> list[PluginSettingEntry]:
        loaded = self._loaded(plugin_id)
        if not loaded.context.is_enabled() or not loaded.context.user_settings:
            raise NotFoundError("插件不存在")
        descriptors = self._descriptor_map(loaded.context.user_settings)
        now = get_clock().now()
        for key, value, unset in items:
            descriptor = descriptors.get(key)
            if descriptor is None:
                raise UnknownSettingError(f"未知插件设置 {key}")
            row = await self._user_row(session, user_id, plugin_id, descriptor.key)
            if unset:
                if row is not None:
                    await session.delete(row)
                continue
            coerced = coerce_descriptor(descriptor, value)
            if row is None:
                session.add(
                    UserPluginSetting(
                        user_id=user_id,
                        plugin_id=plugin_id,
                        key=descriptor.key,
                        value=coerced,
                        updated_at=now,
                    )
                )
            else:
                row.value = coerced
                row.updated_at = now
        return await self.list_user(session, plugin_id, user_id=user_id)

    async def _load_admin_stored(self, session: AsyncSession, plugin_id: str) -> dict[str, object]:
        prefix = f"plugin.{plugin_id}."
        rows = list(await session.scalars(select(AppSetting)))
        stored: dict[str, object] = {}
        for row in rows:
            if not str(row.key).startswith(prefix):
                continue
            name = str(row.key)[len(prefix) :]
            stored[name] = row.value
        return stored

    async def _load_user_stored(
        self, session: AsyncSession, plugin_id: str, user_id: int
    ) -> dict[str, object]:
        rows = list(
            await session.scalars(
                select(UserPluginSetting).where(
                    UserPluginSetting.user_id == user_id,
                    UserPluginSetting.plugin_id == plugin_id,
                )
            )
        )
        return {row.key: row.value for row in rows}

    async def _user_row(
        self,
        session: AsyncSession,
        user_id: int,
        plugin_id: str,
        key: str,
    ) -> UserPluginSetting | None:
        return cast(
            UserPluginSetting | None,
            await session.scalar(
                select(UserPluginSetting).where(
                    UserPluginSetting.user_id == user_id,
                    UserPluginSetting.plugin_id == plugin_id,
                    UserPluginSetting.key == key,
                )
            ),
        )

    def _entry(self, descriptor: SettingDescriptor, stored: object | None) -> PluginSettingEntry:
        from meridian.domain.app_settings.redact import is_secret_setting_key

        value: SettingValue = descriptor.default if stored is None else stored  # type: ignore[assignment]
        if stored is not None:
            try:
                value = coerce_descriptor(descriptor, stored)
            except InvalidSettingError:
                value = descriptor.default
        return PluginSettingEntry(
            key=descriptor.key,
            value=value,
            default=descriptor.default,
            type=descriptor.type,
            overridden=stored is not None,
            description=descriptor.description,
            notes=descriptor.notes,
            minimum=descriptor.minimum,
            maximum=descriptor.maximum,
            choices=descriptor.choices,
            secret=is_secret_setting_key(descriptor.key),
        )
