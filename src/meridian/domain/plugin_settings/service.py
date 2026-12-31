"""插件设置：管理侧走 app_settings 前缀键，用户侧走 user_plugin_settings。"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from typing import Literal, cast

from sqlalchemy import Select, and_, delete, literal, or_, select, text
from sqlalchemy.dialects.postgresql import JSONB, insert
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
from meridian.db.models.tag import Tag
from meridian.db.models.task_organization import TaskProject
from meridian.db.models.user import User
from meridian.db.models.user_plugin_setting import UserPluginSetting
from meridian.domain.app_settings.actions import dispatch_on_change
from meridian.domain.app_settings.redact import is_secret_setting_key
from meridian.domain.app_settings.service import AppSettingsService
from meridian.domain.collections.service import CollectionService
from meridian.domain.users.service import UserService
from meridian.plugins.context import (
    LoadedPlugin,
    remember_plugin_enabled,
    remember_plugin_schedule,
)
from meridian.plugins.declarations import Declaration, catalog_ids, grant_key, page_projects
from meridian.plugins.loader import get_loaded_plugins
from meridian.plugins.manifest import PluginOrigin
from meridian.sync.credentials import decrypt_plugin_setting, encrypt_plugin_setting

ENABLED_NAME = "enabled"
# 插件描述符只允许单节名称，历史上可登记 enabled。宿主开关使用独立存储键。
_USER_ENABLED_KEY = "plugin.enabled"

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
    forced: bool = False
    requires_authorization: bool = False


@dataclass(frozen=True)
class _Policy:
    audience: frozenset[int] | None = None
    mode: str = "默认关闭"

    def allows(self, user_id: int) -> bool:
        return self.audience is None or user_id in self.audience


async def _policy(session: AsyncSession, loaded: LoadedPlugin) -> _Policy:
    if not loaded.context.v2_scopes:
        return _Policy(mode="默认开启" if loaded.context.user_enabled_by_default else "默认关闭")
    if "user" not in loaded.context.v2_scopes:
        return _Policy(frozenset())
    prefix = f"plugin.{loaded.info.id}."
    rows = dict(
        (
            await session.execute(
                select(AppSetting.key, AppSetting.value).where(
                    AppSetting.key.in_(
                        [prefix + "sdk_audience", prefix + "sdk_policy", prefix + "enabled"]
                    )
                )
            )
        )
        .tuples()
        .all()
    )
    if rows.get(prefix + "enabled", True) is not True:
        return _Policy(frozenset())
    audience = rows.get(prefix + "sdk_audience", "*")
    mode = rows.get(prefix + "sdk_policy", "默认关闭")
    if not isinstance(audience, str) or not isinstance(mode, str):
        return _Policy(frozenset())
    ids = (
        None
        if audience == "*"
        else frozenset(int(v) for v in audience.split(",") if v.isdecimal() and len(v) <= 18)
    )
    return _Policy(ids, mode)


async def lock_plugin_settings(session: AsyncSession, plugin_id: str, *, writing: bool) -> None:
    """将设置修改与插件提交前的最后复验串行化，含首次插入和删除。"""
    loaded = get_loaded_plugins().get(plugin_id)
    if loaded is None or not loaded.context.v2_scopes:
        return
    stmt = (
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))")
        if writing
        else text("SELECT pg_advisory_xact_lock_shared(hashtextextended(:key,0))")
    )
    await session.execute(stmt, {"key": "meridian.plugin_settings." + plugin_id})


class PluginSettingsService:
    def _loaded(self, plugin_id: str) -> LoadedPlugin:
        loaded = get_loaded_plugins().get(plugin_id)
        if loaded is None:
            raise NotFoundError("插件不存在")
        return loaded

    def summaries(self) -> list[PluginSummary]:
        """返回管理员可见的插件及其全局启用状态。"""
        loaded = get_loaded_plugins().plugins
        return [
            self._summary(item, item.context.is_enabled()) for _, item in sorted(loaded.items())
        ]

    @staticmethod
    async def _granted_plugins(session: AsyncSession, user_id: int) -> set[str]:
        expected = {
            pid: grant_key(plugin.module)
            for pid, plugin in get_loaded_plugins().plugins.items()
            if "user" in plugin.context.v2_scopes
        }
        if not expected:
            return set()
        entries = await session.execute(
            select(UserPluginSetting.plugin_id, UserPluginSetting.key).where(
                UserPluginSetting.user_id == user_id,
                UserPluginSetting.plugin_id.in_(expected.keys()),
                UserPluginSetting.key.in_(expected.values()),
                UserPluginSetting.value == literal(True, type_=JSONB),
            )
        )
        return {pid for pid, key in entries if expected[pid] == key}

    async def is_user_authorized(self, session: AsyncSession, plugin_id: str, user_id: int) -> bool:
        """投递及长连接每次复验启用策略和用户当前授权，不读取明文密钥。"""
        if not await self.is_user_enabled(session, plugin_id, user_id):
            return False
        loaded = self._loaded(plugin_id)
        return not loaded.context.v2_scopes or plugin_id in await self._granted_plugins(
            session, user_id
        )

    async def user_summaries(self, session: AsyncSession, user_id: int) -> list[PluginSummary]:
        """列出用户可操作的插件，包括用户已禁用的插件。"""
        enabled_ids = await self.enabled_plugin_ids_for_user(session, user_id)
        grants = await self._granted_plugins(session, user_id)
        result = []
        for plugin_id, item in sorted(get_loaded_plugins().plugins.items()):
            policy = await _policy(session, item)
            if item.context.is_enabled() and policy.allows(user_id):
                result.append(
                    self._summary(
                        item,
                        plugin_id in enabled_ids,
                        forced=policy.mode == "强制开启",
                        requires_authorization=bool(item.context.v2_scopes)
                        and plugin_id not in grants,
                    )
                )
        return result

    @staticmethod
    def _summary(
        loaded: LoadedPlugin,
        enabled: bool,
        *,
        forced: bool = False,
        requires_authorization: bool = False,
    ) -> PluginSummary:
        return PluginSummary(
            id=loaded.info.id,
            name=loaded.info.name,
            version=loaded.info.version,
            origin=loaded.info.origin,
            enabled=enabled,
            has_user_settings=bool(loaded.context.user_settings),
            forced=forced,
            requires_authorization=requires_authorization,
            has_admin_settings=True,  # 宿主至少有 enabled
        )

    async def set_user_enabled(
        self, session: AsyncSession, plugin_id: str, user_id: int, *, enabled: bool
    ) -> PluginSummary:
        """登记当前用户选择，保留已保存的插件设置。"""
        loaded = self._loaded(plugin_id)
        await lock_plugin_settings(session, plugin_id, writing=True)
        policy = await _policy(session, loaded)
        if not loaded.context.is_enabled() or not policy.allows(user_id):
            raise NotFoundError("插件不存在")
        if policy.mode == "强制开启":
            raise InvalidSettingError("该插件由管理员强制启用")
        await UserService().get_active(session, user_id)
        stmt = insert(UserPluginSetting).values(
            user_id=user_id,
            plugin_id=plugin_id,
            key=_USER_ENABLED_KEY,
            value=enabled,
            updated_at=get_clock().now(),
        )
        await session.execute(
            stmt.on_conflict_do_update(
                index_elements=["user_id", "plugin_id", "key"],
                set_={"value": stmt.excluded.value, "updated_at": stmt.excluded.updated_at},
            )
        )
        return self._summary(
            loaded,
            enabled,
            requires_authorization=bool(loaded.context.v2_scopes)
            and plugin_id not in await self._granted_plugins(session, user_id),
        )

    async def enabled_plugin_ids_for_user(
        self, session: AsyncSession, user_id: int
    ) -> frozenset[str]:
        """一次读取当前用户的开关覆盖，供已认证入口筛选插件能力。"""
        loaded = {
            plugin_id: item
            for plugin_id, item in get_loaded_plugins().plugins.items()
            if item.context.is_enabled()
        }
        if not loaded:
            return frozenset()
        setting = UserPluginSetting
        stmt = (
            select(setting.plugin_id, setting.value)
            .select_from(User)
            .outerjoin(
                setting,
                and_(
                    setting.user_id == User.id,
                    setting.key == _USER_ENABLED_KEY,
                    setting.plugin_id.in_(tuple(loaded)),
                ),
            )
            .where(User.id == user_id, User.is_active.is_(True), User.deleted_at.is_(None))
        )
        rows = (await session.execute(stmt)).tuples().all()
        if not rows:
            return frozenset()
        overrides = dict(rows)
        result = set()
        for plugin_id, item in loaded.items():
            policy = await _policy(session, item)
            if policy.allows(user_id) and (
                policy.mode == "强制开启"
                or overrides.get(plugin_id, policy.mode == "默认开启") is True
            ):
                result.add(plugin_id)
        return frozenset(result)

    async def is_user_enabled(self, session: AsyncSession, plugin_id: str, user_id: int) -> bool:
        """检查插件与账户当前是否有效，并应用用户覆盖。"""
        loaded = get_loaded_plugins().get(plugin_id)
        if loaded is None or not loaded.context.is_enabled():
            return False
        stmt = self._enabled_users(loaded, await _policy(session, loaded)).where(User.id == user_id)
        return await session.scalar(stmt) is not None

    async def list_enabled_user_ids(
        self,
        session: AsyncSession,
        plugin_id: str,
        *,
        before_id: int | None = None,
        limit: int = 50,
    ) -> list[int]:
        """从最新用户开始按 ID 取一页，跳过停用、软删除和未启用插件的用户。"""
        if not 1 <= limit <= 200:
            raise ValueError("limit 必须在 1 到 200 之间")
        loaded = get_loaded_plugins().get(plugin_id)
        if loaded is None or not loaded.context.is_enabled():
            return []
        stmt = self._enabled_users(loaded, await _policy(session, loaded))
        if before_id is not None:
            stmt = stmt.where(User.id < before_id)
        return list(await session.scalars(stmt.order_by(User.id.desc()).limit(limit)))

    @staticmethod
    def _enabled_users(loaded: LoadedPlugin, policy: _Policy) -> Select[tuple[int]]:
        setting = UserPluginSetting
        explicitly_enabled = setting.value == literal(True, type_=JSONB)
        enabled = (
            or_(explicitly_enabled, setting.id.is_(None))
            if policy.mode == "默认开启"
            else explicitly_enabled
        )
        return (
            select(User.id)
            .outerjoin(
                setting,
                and_(
                    setting.user_id == User.id,
                    setting.plugin_id == loaded.info.id,
                    setting.key == _USER_ENABLED_KEY,
                ),
            )
            .where(
                User.is_active.is_(True),
                User.deleted_at.is_(None),
                literal(True) if policy.mode == "强制开启" else enabled,
                literal(True) if policy.audience is None else User.id.in_(policy.audience),
            )
        )

    async def get_user_values(
        self, session: AsyncSession, plugin_id: str, user_id: int
    ) -> dict[str, SettingValue]:
        """读取已启用用户的插件设置，解析默认值和该用户保存的覆盖。"""
        if not await self.is_user_enabled(session, plugin_id, user_id):
            raise NotFoundError("插件不存在")
        descriptors = self.user_descriptors(plugin_id)
        stored = await self._load_user_stored(session, plugin_id, user_id)
        return {item.key: self._entry(item, stored.get(item.key)).value for item in descriptors}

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
            collection = await CollectionService().get_owned(session, user_id, collection_id)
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

    async def _connection_changes(
        self,
        session: AsyncSession,
        plugin_id: str,
        items: list[tuple[str, object | None, bool]],
        *,
        user_id: int | None,
    ) -> list[tuple[str, object | None, bool]]:
        """连接身份改变时清除原凭据，除非同一次保存提供了新凭据。"""
        plugin = self._loaded(plugin_id)
        if not plugin.context.v2_scopes:
            return items
        patch = {key: (value, unset) for key, value, unset in items}
        if len(patch) != len(items):
            raise InvalidSettingError("不能重复提交同一个设置")
        prefixes = [
            f"sdk_{connection.name}_"
            for connection in plugin.module.connections
            if connection.shared == (user_id is None)
        ]
        bindings = {
            prefix + "credential": [prefix + "endpoint", prefix + "account"] for prefix in prefixes
        }
        if user_id is not None:
            bindings.update({s.key: s.bound_to for s in plugin.module.settings if s.bound_to})
        if not bindings:
            return items
        stored = (
            await self._load_admin_stored(session, plugin_id)
            if user_id is None
            else await self._load_user_stored(session, plugin_id, user_id)
        )
        for secret, keys in bindings.items():
            for key in keys:
                if key not in patch:
                    continue
                value, unset = patch[key]
                if ("" if unset else value) == stored.get(key, ""):
                    continue
                if patch.get(secret, (None, False))[0] in (None, ""):
                    patch[secret] = (None, True)
                break
        return [(key, value, unset) for key, (value, unset) in patch.items()]

    async def patch_admin(
        self,
        session: AsyncSession,
        plugin_id: str,
        items: list[tuple[str, object | None, bool]],
        *,
        actor_id: int | None,
    ) -> list[PluginSettingEntry]:
        await lock_plugin_settings(session, plugin_id, writing=True)
        descriptors = self._descriptor_map(self.admin_descriptors(plugin_id))
        items = await self._connection_changes(session, plugin_id, items, user_id=None)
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
        if (
            not loaded.context.is_enabled()
            or not loaded.context.user_settings
            or not (await _policy(session, loaded)).allows(user_id)
        ):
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
        await lock_plugin_settings(session, plugin_id, writing=True)
        if (
            not loaded.context.is_enabled()
            or not loaded.context.user_settings
            or not (await _policy(session, loaded)).allows(user_id)
        ):
            raise NotFoundError("插件不存在")
        descriptors = self._descriptor_map(loaded.context.user_settings)
        items = await self._connection_changes(session, plugin_id, items, user_id=user_id)
        # 变更授权时一并移除历史权限集的授权，防止降级后恢复已撤回的访问。
        if loaded.context.v2_scopes and any(key.startswith("sdk_grant_") for key, _, _ in items):
            await session.execute(
                delete(UserPluginSetting).where(
                    UserPluginSetting.user_id == user_id,
                    UserPluginSetting.plugin_id == plugin_id,
                    UserPluginSetting.key.startswith("sdk_grant_", autoescape=True),
                    UserPluginSetting.key.not_in(descriptors.keys()),
                )
            )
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
            if (
                isinstance(loaded.module, Declaration)
                and loaded.module.task_catalog
                and key in ("sdk_catalog_projects", "sdk_catalog_tags")
            ):
                allowed = catalog_ids(coerced)
                table = TaskProject if key == "sdk_catalog_projects" else Tag
                if set(
                    await session.scalars(
                        select(table.id).where(table.user_id == user_id, table.id.in_(allowed))
                    )
                ) != set(allowed):
                    raise InvalidSettingError("请选择本人可用的项目或标签")
            if isinstance(loaded.module, Declaration) and loaded.module.project_page:
                if key == "sdk_page_projects":
                    ids = page_projects(coerced)
                    owned = await session.scalars(
                        select(TaskProject.id).where(
                            TaskProject.user_id == user_id, TaskProject.id.in_(ids)
                        )
                    )
                    if set(owned) != set(ids):
                        raise InvalidSettingError("请选择本人可用项目")
                if (
                    key in ("sdk_page_calendars", "sdk_board_calendars")
                    and isinstance(coerced, list)
                    and (len(coerced) > 50 or any(i >= 2**53 for i in coerced))
                ):
                    raise InvalidSettingError("请选择最多 50 本有效日历")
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
        await session.flush()
        return await self.list_user(session, plugin_id, user_id=user_id)

    async def _load_admin_stored(self, session: AsyncSession, plugin_id: str) -> dict[str, object]:
        prefix = f"plugin.{plugin_id}."
        rows = list(
            await session.scalars(
                select(AppSetting)
                .where(AppSetting.key.startswith(prefix, autoescape=True))
                .execution_options(populate_existing=True)
            )
        )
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
                select(UserPluginSetting)
                .execution_options(populate_existing=True)
                .where(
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
                select(UserPluginSetting)
                .execution_options(populate_existing=True)
                .where(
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
            value=deepcopy(value),
            default=deepcopy(descriptor.default),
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
