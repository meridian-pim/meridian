"""插件设置：管理侧走 app_settings 前缀键，用户侧走 user_plugin_settings。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, cast

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import get_clock
from meridian.core.config import get_settings
from meridian.core.errors import (
    InvalidPayloadError,
    InvalidSettingError,
    NotFoundError,
    UnknownSettingError,
)
from meridian.core.job_registry import JOBS, plugin_schedule_admin_keys
from meridian.core.settings_registry import (
    OnChange,
    SettingDescriptor,
    SettingType,
    SettingValue,
    coerce_descriptor,
)
from meridian.db.models.app_settings import AppSetting
from meridian.db.models.user_plugin_setting import UserPluginSetting
from meridian.domain.app_settings.actions import dispatch_on_change
from meridian.domain.app_settings.redact import is_secret_setting_key
from meridian.domain.app_settings.service import AppSettingsService
from meridian.domain.collections.service import CollectionService
from meridian.plugins.context import (
    LoadedPlugin,
    remember_plugin_enabled,
    remember_plugin_schedule,
)
from meridian.plugins.loader import get_loaded_plugins
from meridian.plugins.manifest import PluginOrigin
from meridian.sync.credentials import decrypt_plugin_setting, encrypt_plugin_setting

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


def _is_secret(descriptor: SettingDescriptor) -> bool:
    return descriptor.secret or is_secret_setting_key(descriptor.key)


def _app_secret() -> str:
    return get_settings().app_secret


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
    collection_kind: Literal["calendar", "addressbook"] | None
    collection_writable_only: bool
    visible_when_key: str | None
    visible_when_equals: bool | int | str | None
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

    async def _require_collection_owned(
        self,
        session: AsyncSession,
        user_id: int,
        descriptor: SettingDescriptor,
        value: SettingValue,
    ) -> None:
        if descriptor.type not in (SettingType.COLLECTION, SettingType.COLLECTION_LIST):
            return
        kind = descriptor.collection_kind
        if descriptor.type is SettingType.COLLECTION_LIST:
            if not isinstance(value, list):
                return
            collection_ids = value
        elif isinstance(value, int) and not isinstance(value, bool):
            collection_ids = [value]
        else:
            return
        for collection_id in collection_ids:
            if not isinstance(collection_id, int) or isinstance(collection_id, bool):
                continue
            if descriptor.type is SettingType.COLLECTION and collection_id == 0:
                continue
            collection = await CollectionService().get_owned(
                session, user_id, collection_id
            )
            if kind is not None and collection.type != kind:
                raise InvalidSettingError(
                    f"{descriptor.key} 需要 {kind} 类型的集合，得到 {collection.type}"
                )
            if descriptor.collection_writable_only and not collection.is_writable:
                raise InvalidSettingError(
                    f"{descriptor.key} 需要可写集合，得到 {collection.source_type}"
                )

    async def hydrate_enabled(self, session: AsyncSession) -> None:
        for plugin_id in get_loaded_plugins().ids():
            key = storage_key(plugin_id, ENABLED_NAME)
            row = await session.get(AppSetting, key)
            if row is None:
                remember_plugin_enabled(plugin_id, True)
            else:
                remember_plugin_enabled(plugin_id, bool(row.value))
            admin_map = self._descriptor_map(self.admin_descriptors(plugin_id))
            prefix = f"plugin.{plugin_id}."
            for descriptor in JOBS.descriptors(include_hidden=True):
                if not descriptor.name.startswith(prefix):
                    continue
                for name in (
                    descriptor.schedule_hour_key,
                    descriptor.schedule_minute_key,
                    descriptor.schedule_interval_key,
                ):
                    if name is None:
                        continue
                    admin_descriptor = admin_map.get(name)
                    full = storage_key(plugin_id, name)
                    row = await session.get(AppSetting, full)
                    if row is not None:
                        value = row.value
                    elif (
                        admin_descriptor is not None
                        and isinstance(admin_descriptor.default, int)
                        and not isinstance(admin_descriptor.default, bool)
                    ):
                        value = admin_descriptor.default
                    else:
                        continue
                    if isinstance(value, int) and not isinstance(value, bool):
                        remember_plugin_schedule(plugin_id, name, value)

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
        schedule_keys = plugin_schedule_admin_keys(plugin_id)
        now = get_clock().now()
        patched_on_changes: set[OnChange] = set()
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
                if descriptor.key in schedule_keys:
                    default = descriptor.default
                    if isinstance(default, int) and not isinstance(default, bool):
                        remember_plugin_schedule(plugin_id, descriptor.key, default)
                patched_on_changes.add(descriptor.on_change)
                continue
            secret = _is_secret(descriptor)
            if secret and value in (None, "") and row is not None:
                continue
            coerced = coerce_descriptor(descriptor, value)
            if actor_id is not None:
                await self._require_collection_owned(session, actor_id, descriptor, coerced)
            stored_value: SettingValue = coerced
            if secret:
                stored_value = encrypt_plugin_setting(str(coerced), app_secret=_app_secret())
            if row is None:
                session.add(
                    AppSetting(
                        key=full,
                        value=stored_value,
                        updated_at=now,
                        updated_by=actor_id,
                    )
                )
            else:
                row.value = stored_value
                row.updated_at = now
                row.updated_by = actor_id
            if descriptor.key == ENABLED_NAME:
                remember_plugin_enabled(plugin_id, bool(coerced))
            if (
                (
                    descriptor.key in schedule_keys
                    or descriptor.on_change is OnChange.RESCHEDULE_JOBS
                )
                and isinstance(coerced, int)
                and not isinstance(coerced, bool)
            ):
                remember_plugin_schedule(plugin_id, descriptor.key, coerced)
            patched_on_changes.add(descriptor.on_change)
        await session.flush()
        runtime = await AppSettingsService().get_snapshot(session)
        for action in patched_on_changes:
            if action is OnChange.NONE:
                continue
            await dispatch_on_change(session, action, runtime)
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
            secret = _is_secret(descriptor)
            if secret and value in (None, "") and row is not None:
                continue
            coerced = coerce_descriptor(descriptor, value)
            await self._require_collection_owned(session, user_id, descriptor, coerced)
            stored_value: SettingValue = coerced
            if secret:
                stored_value = encrypt_plugin_setting(str(coerced), app_secret=_app_secret())
            if row is None:
                session.add(
                    UserPluginSetting(
                        user_id=user_id,
                        plugin_id=plugin_id,
                        key=descriptor.key,
                        value=stored_value,
                        updated_at=now,
                    )
                )
            else:
                row.value = stored_value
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
        secret = _is_secret(descriptor)
        plaintext: object | None = stored
        if secret and isinstance(stored, str):
            try:
                plaintext = decrypt_plugin_setting(stored, app_secret=_app_secret())
            except InvalidPayloadError:
                plaintext = None
        value: SettingValue = descriptor.default if plaintext is None else plaintext  # type: ignore[assignment]
        if plaintext is not None:
            try:
                value = coerce_descriptor(descriptor, plaintext)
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
            collection_kind=descriptor.collection_kind,
            collection_writable_only=descriptor.collection_writable_only,
            visible_when_key=descriptor.visible_when_key,
            visible_when_equals=descriptor.visible_when_equals,
            choices=descriptor.choices,
            secret=secret,
        )
