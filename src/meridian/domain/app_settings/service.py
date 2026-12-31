"""运行时配置的读写与进程内快照缓存。

事务边界：由调用方持有 session，本服务只 flush，不 commit。
"""

from __future__ import annotations

import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from meridian.core.clock import get_clock
from meridian.core.errors import InvalidPayloadError, InvalidSettingError
from meridian.core.logging import get_logger
from meridian.core.settings_registry import (
    REGISTRY,
    OnChange,
    SettingDescriptor,
    SettingType,
    SettingValue,
    SettingValues,
)
from meridian.db.models.app_settings import AppSetting
from meridian.db.models.audit import AuditLog
from meridian.db.types import ActorType
from meridian.domain.app_settings.actions import dispatch_on_change
from meridian.domain.app_settings.runtime import RuntimeSettings

log = get_logger(__name__)

SNAPSHOT_TTL_SECONDS = 5.0
_boot_restart_values: dict[str, object] | None = None
_generation: int = 0
_cached: RuntimeSettings | None = None
_cached_at: float | None = None
_cached_generation: int = -1


@dataclass(frozen=True, slots=True, kw_only=True)
class SettingEntry:
    key: str
    group: str
    type: SettingType
    value: SettingValue
    default: SettingValue
    overridden: bool
    on_change: OnChange
    restart_required: bool
    description: str
    notes: str
    takes_effect_immediately: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class SettingPatch:
    key: str
    unset: bool = False
    value: object | None = None


def _restart_required_values(runtime: RuntimeSettings) -> dict[str, object]:
    values: dict[str, object] = {}
    for descriptor in REGISTRY.descriptors():
        if not descriptor.restart_required:
            continue
        group, name = descriptor.key.split(".", maxsplit=1)
        values[descriptor.key] = getattr(getattr(runtime, group), name)
    return values


def capture_boot_restart_values(runtime: RuntimeSettings) -> None:
    """记下启动时 ``restart_required`` 键的值，供 ``pending_restart_keys`` 对比。"""
    global _boot_restart_values
    _boot_restart_values = _restart_required_values(runtime)


def reset_boot_restart_values() -> None:
    """测试用：丢掉启动指纹。"""
    global _boot_restart_values
    _boot_restart_values = None


def pending_restart_keys(runtime: RuntimeSettings) -> list[str]:
    """当前值与启动指纹不同的 ``restart_required`` 键。"""
    boot = _boot_restart_values
    if boot is None:
        return []
    current = _restart_required_values(runtime)
    return sorted(key for key, value in current.items() if value != boot.get(key))


def bump_generation() -> int:
    """写路径调用。使缓存立刻失效。返回新 generation。"""
    global _generation
    _generation += 1
    return _generation


def invalidate_snapshot_cache() -> None:
    """测试用：丢掉缓存。下次 ``get_snapshot`` 会重新读库。"""
    global _cached, _cached_at, _cached_generation
    _cached = None
    _cached_at = None
    _cached_generation = -1


def prime_snapshot_cache(snapshot: RuntimeSettings) -> None:
    """测试 / 同进程注入：把一份快照写入缓存，供 ``cached_snapshot`` 立即读到。"""
    _remember_snapshot(snapshot)


def cached_snapshot() -> RuntimeSettings:
    """无 session 时的只读访问（worker 心跳、已注入过的请求）。

    有缓存就返回缓存（**不**看 TTL），否则 ``RuntimeSettings.defaults()``。
    不读库。HTTP 安全头 / DAV 调试中间件应走 ``load_live_snapshot``，
    以便跨进程的 ``meridian config set`` 能在 TTL 后生效。
    """
    if _cached is not None:
        return _cached
    return RuntimeSettings.defaults()


async def load_live_snapshot(
    factory: async_sessionmaker[AsyncSession] | None,
) -> RuntimeSettings:
    """HTTP 热路径：generation+TTL 内用缓存，过期则读库。

    无 factory（测试里尚未跑 lifespan）时退回 ``cached_snapshot()``。
    """
    fresh = _snapshot_if_fresh()
    if fresh is not None:
        return fresh
    if factory is None:
        return cached_snapshot()
    try:
        async with factory() as session:
            return await AppSettingsService().get_snapshot(session)
    except Exception as exc:
        log.warning("meridian.settings.live_snapshot_failed", error=str(exc))
        return cached_snapshot()


def _snapshot_if_fresh() -> RuntimeSettings | None:
    cached = _cached
    cached_at = _cached_at
    if cached is None or cached_at is None:
        return None
    if _cached_generation != _generation:
        return None
    if time.monotonic() - cached_at >= SNAPSHOT_TTL_SECONDS:
        return None
    return cached


def _remember_snapshot(snapshot: RuntimeSettings) -> None:
    global _cached, _cached_at, _cached_generation
    _cached = snapshot
    _cached_at = time.monotonic()
    _cached_generation = _generation


def _jsonish(value: object) -> object:
    """审计 detail 只放 JSON 友好值。"""
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return dict(value)
    if isinstance(value, list):
        return list(value)
    if value is None:
        return None
    return str(value)


def _to_entry(
    descriptor: SettingDescriptor,
    stored: Mapping[str, object],
    merged: SettingValues,
) -> SettingEntry:
    return SettingEntry(
        key=descriptor.key,
        group=descriptor.key.split(".", maxsplit=1)[0],
        type=descriptor.type,
        value=merged.raw[descriptor.key],
        default=descriptor.default,
        overridden=descriptor.key in stored,
        on_change=descriptor.on_change,
        restart_required=descriptor.restart_required,
        description=descriptor.description,
        notes=descriptor.notes,
        takes_effect_immediately=descriptor.takes_effect_immediately,
    )


def _record_audit(
    session: AsyncSession,
    *,
    actor_id: int | None,
    action: str,
    source: str,
    key: str,
    old: object,
    new: object,
    apply: bool,
) -> None:
    session.add(
        AuditLog(
            user_id=actor_id,
            actor_type=ActorType.USER if actor_id is not None else ActorType.SYSTEM,
            action=action,
            target_type="app_settings",
            source=source,
            detail={
                "key": key,
                "old": _jsonish(old),
                "new": _jsonish(new),
                "apply": apply,
            },
            created_at=get_clock().now(),
        )
    )


class AppSettingsService:
    async def _load_stored(self, session: AsyncSession) -> dict[str, object]:
        # 插件管理侧可能包含密文，运行时快照在 SQL 层就排除整个命名空间。
        rows = await session.execute(
            select(AppSetting.key, AppSetting.value).where(~AppSetting.key.startswith("plugin."))
        )
        return dict(rows.tuples().all())

    async def get_snapshot(self, session: AsyncSession) -> RuntimeSettings:
        """命中缓存（generation 一致且 monotonic 年龄 < TTL）则返回；

        否则 读取非插件 app_settings，REGISTRY.merge，from_values，写入缓存。
        读路径不要调用 REGISTRY.validate（坏的跨键组合只 warning，不能 500）。
        如果 SELECT 失败（表还不存在等），log.warning 并返回 defaults()。
        """
        fresh = _snapshot_if_fresh()
        if fresh is not None:
            return fresh
        try:
            stored = await self._load_stored(session)
        except SQLAlchemyError as exc:
            log.warning("meridian.settings.snapshot_load_failed", error=str(exc))
            return RuntimeSettings.defaults()
        snapshot = RuntimeSettings.from_values(REGISTRY.merge(stored))
        _remember_snapshot(snapshot)
        return snapshot

    async def list_current(self, session: AsyncSession) -> list[SettingEntry]:
        """每个描述符一行：key, type, value, default, overridden, on_change,
        restart_required, description, notes, takes_effect_immediately。"""
        stored = await self._load_stored(session)
        merged = REGISTRY.merge(stored)
        return [_to_entry(descriptor, stored, merged) for descriptor in REGISTRY.descriptors()]

    async def get(self, session: AsyncSession, key: str) -> SettingEntry:
        """REGISTRY.get 未知键 → UnknownSettingError。"""
        descriptor = REGISTRY.get(key)
        stored = await self._load_stored(session)
        return _to_entry(descriptor, stored, REGISTRY.merge(stored))

    async def set(
        self,
        session: AsyncSession,
        key: str,
        value: object,
        *,
        actor_id: int | None,
        apply: bool = False,
        source: str = "cli",
    ) -> RuntimeSettings:
        """写入覆盖行；``apply=True`` 时在本进程执行 on_change。不 commit。"""
        descriptor = REGISTRY.get(key)
        coerced = REGISTRY.coerce(key, value)
        stored = await self._load_stored(session)
        old = stored.get(descriptor.key, descriptor.default)
        stored[descriptor.key] = coerced
        merged = REGISTRY.merge(stored)
        REGISTRY.validate(merged.raw)

        now = get_clock().now()
        row = await session.get(AppSetting, descriptor.key)
        if row is None:
            session.add(
                AppSetting(
                    key=descriptor.key,
                    value=coerced,
                    updated_at=now,
                    updated_by=actor_id,
                )
            )
        else:
            row.value = coerced
            row.updated_at = now
            row.updated_by = actor_id

        _record_audit(
            session,
            actor_id=actor_id,
            action="settings.set",
            source=source,
            key=descriptor.key,
            old=old,
            new=coerced,
            apply=apply,
        )
        return await self._after_write(session, descriptor=descriptor, apply=apply)

    async def unset(
        self,
        session: AsyncSession,
        key: str,
        *,
        actor_id: int | None,
        apply: bool = False,
        source: str = "cli",
    ) -> RuntimeSettings:
        """删行 = 恢复默认。键必须是已登记描述符。不存在的覆盖行：仍算成功（幂等），审计 old=new=default。"""
        descriptor = REGISTRY.get(key)
        stored = await self._load_stored(session)
        old = stored.get(descriptor.key, descriptor.default)
        stored.pop(descriptor.key, None)
        merged = REGISTRY.merge(stored)
        REGISTRY.validate(merged.raw)

        row = await session.get(AppSetting, descriptor.key)
        if row is not None:
            await session.delete(row)

        _record_audit(
            session,
            actor_id=actor_id,
            action="settings.unset",
            source=source,
            key=descriptor.key,
            old=old,
            new=descriptor.default,
            apply=apply,
        )
        return await self._after_write(session, descriptor=descriptor, apply=apply)

    async def set_many(
        self,
        session: AsyncSession,
        patches: Sequence[SettingPatch],
        *,
        actor_id: int | None,
        apply: bool = False,
        source: str = "rest",
    ) -> RuntimeSettings:
        """一次写入多键（set 或 unset）。先合并再校验跨键约束，再写库。不 commit。

        ``apply=True`` 时对本批涉及的每个不同 ``on_change`` 执行一次动作（``none`` 跳过）。
        副作用：改 ``app_settings``、写 ``audit_log``；apply 时可能入队 job 或改本进程状态。
        """
        if not patches:
            raise InvalidPayloadError("没有可更新的配置项")
        seen: set[str] = set()
        planned: list[tuple[SettingDescriptor, object, object, bool]] = []
        stored = await self._load_stored(session)
        for patch in patches:
            descriptor = REGISTRY.get(patch.key)
            if descriptor.key in seen:
                raise InvalidPayloadError("同一请求不能重复写入同一配置键", key=descriptor.key)
            seen.add(descriptor.key)
            old = stored.get(descriptor.key, descriptor.default)
            if patch.unset:
                stored.pop(descriptor.key, None)
                planned.append((descriptor, old, descriptor.default, True))
                continue
            if patch.value is None:
                raise InvalidSettingError(f"{descriptor.key} 需要值，或使用 unset")
            coerced = REGISTRY.coerce(descriptor.key, patch.value)
            stored[descriptor.key] = coerced
            planned.append((descriptor, old, coerced, False))

        merged = REGISTRY.merge(stored)
        REGISTRY.validate(merged.raw)

        now = get_clock().now()
        for descriptor, old, new, unset in planned:
            row = await session.get(AppSetting, descriptor.key)
            if unset:
                if row is not None:
                    await session.delete(row)
                action = "settings.unset"
            elif row is None:
                session.add(
                    AppSetting(
                        key=descriptor.key,
                        value=new,
                        updated_at=now,
                        updated_by=actor_id,
                    )
                )
                action = "settings.set"
            else:
                row.value = new
                row.updated_at = now
                row.updated_by = actor_id
                action = "settings.set"
            _record_audit(
                session,
                actor_id=actor_id,
                action=action,
                source=source,
                key=descriptor.key,
                old=old,
                new=new,
                apply=apply,
            )

        await session.flush()
        bump_generation()
        snapshot = await self.get_snapshot(session)
        if apply:
            dispatched: set[OnChange] = set()
            for descriptor, _old, _new, _unset in planned:
                action = descriptor.on_change
                if action is OnChange.NONE or action in dispatched:
                    continue
                dispatched.add(action)
                await dispatch_on_change(session, action, snapshot)
        return snapshot

    async def _after_write(
        self,
        session: AsyncSession,
        *,
        descriptor: SettingDescriptor,
        apply: bool,
    ) -> RuntimeSettings:
        await session.flush()
        bump_generation()
        snapshot = await self.get_snapshot(session)
        if apply:
            await dispatch_on_change(session, descriptor.on_change, snapshot)
        return snapshot
