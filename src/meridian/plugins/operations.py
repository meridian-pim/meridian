"""插件持久存储与用户同步操作。"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession

from meridian.core.errors import ConflictError, NotFoundError
from meridian.core.logging import get_logger
from meridian.db.session import (
    AFTER_COMMIT_KEY,
    create_session_factory,
    create_unpooled_engine,
    session_scope,
)
from meridian.domain.plugin_settings.storage import PluginStorageService
from meridian.domain.users.service import UserService
from meridian.plugins.loader import get_loaded_plugins

if TYPE_CHECKING:
    from meridian.domain.app_settings.runtime import RuntimeSettings
    from meridian.plugins.sdk import PluginUserContext

log = get_logger(__name__)

_SYNC_SCOPE = "meridian_plugin_sync_scope"
_TRY_SYNC_LOCK = text("SELECT pg_try_advisory_xact_lock(hashtextextended(:name, 0))")
_PHASE_LOCK_TIMEOUT = text("SET LOCAL lock_timeout = '5s'")

type PluginSyncCallback = Callable[
    [AsyncSession, "PluginUserContext", "RuntimeSettings"], Awaitable[dict[str, int]]
]


@dataclass(frozen=True, slots=True)
class PluginRunStatus:
    """最近一次运行及最近一次成功的安全摘要。"""

    last_attempt_at: datetime
    last_success_at: datetime | None
    error_code: str | None
    counts: dict[str, int]


class PluginInstanceStorage:
    """限定在当前插件命名空间的实例级 JSON 存储。"""

    def __init__(self, plugin_id: str) -> None:
        self._plugin_id = plugin_id
        self._service = PluginStorageService(plugin_id)

    def _require_enabled(self) -> None:
        loaded = get_loaded_plugins().get(self._plugin_id)
        if loaded is None or not loaded.context.is_enabled():
            raise NotFoundError("插件不存在")

    async def get(self, session: AsyncSession, key: str, default: Any = None) -> Any:
        """读取插件自己的实例级键。"""
        self._require_enabled()
        return await self._service.get_instance(session, key, default)

    async def set(self, session: AsyncSession, key: str, value: object) -> None:
        """写入插件自己的实例级 JSON 值。"""
        self._require_enabled()
        await self._service.set_instance(session, key, value)

    async def delete(self, session: AsyncSession, key: str) -> None:
        """删除插件自己的实例级键。"""
        self._require_enabled()
        await self._service.delete_instance(session, key)


class PluginUserStorage:
    """限定在当前插件与当前用户的 JSON 存储。"""

    def __init__(self, user: PluginUserContext) -> None:
        self._user = user
        self._service = PluginStorageService(user.plugin_id)

    async def get(self, session: AsyncSession, key: str, default: Any = None) -> Any:
        """读取当前用户的插件数据。"""
        await _require_enabled(session, self._user)
        return await self._service.get_user(session, self._user.user_id, key, default)

    async def set(self, session: AsyncSession, key: str, value: object) -> None:
        """写入当前用户的插件数据。"""
        await _require_enabled(session, self._user)
        await self._service.set_user(session, self._user.user_id, key, value)

    async def delete(self, session: AsyncSession, key: str) -> None:
        """删除当前用户的插件数据。"""
        await _require_enabled(session, self._user)
        await self._service.delete_user(session, self._user.user_id, key)


class _SyncDisabled(NotFoundError):
    """系统在同步中重新检查到插件或账号已关闭。"""


async def _require_enabled(session: AsyncSession, user: PluginUserContext) -> None:
    if not await user.is_enabled(session):
        raise _SyncDisabled("插件不存在")


@asynccontextmanager
async def _sync_savepoint(session: AsyncSession) -> AsyncIterator[None]:
    """回滚保存点时撤销此次同步回调登记的提交后操作。"""
    existing_hooks = len(session.info.get(AFTER_COMMIT_KEY, ()))
    try:
        async with session.begin_nested():
            yield
    except BaseException:
        hooks = session.info.get(AFTER_COMMIT_KEY)
        if hooks is not None:
            del hooks[existing_hooks:]
        raise


@dataclass(slots=True)
class _SyncScope:
    user: PluginUserContext
    engine: AsyncEngine | None = None


@asynccontextmanager
async def plugin_session(session: AsyncSession) -> AsyncIterator[AsyncSession]:
    """为同步回调打开独立短事务，在进入和提交前复核该用户的插件授权。

    在同一次同步中复用从宿主会话的数据库连接配置构造的无池引擎。宿主持有锁的事务
    占用一条连接，短事务不再等待同一个连接池，连接池仅允许一条连接时也可运行。
    独立事务最多等锁五秒，以免阻塞在外层会话尚未提交的写入上。
    """
    scope = session.info.get(_SYNC_SCOPE)
    if not isinstance(scope, _SyncScope):
        raise RuntimeError("独立插件事务需要正在执行的同步回调")
    if scope.engine is None:
        bind = session.bind
        if isinstance(bind, AsyncConnection):
            bind = bind.engine
        if not isinstance(bind, AsyncEngine):
            raise RuntimeError("插件同步会话缺少数据库引擎")
        scope.engine = create_unpooled_engine(bind.url)
    async with session_scope(create_session_factory(scope.engine)) as independent:
        await independent.execute(_PHASE_LOCK_TIMEOUT)
        await _require_enabled(independent, scope.user)
        yield independent
        await _require_enabled(independent, scope.user)


class PluginUserOperations:
    """在可信插件 ID 和用户身份下执行同步并提供运行摘要。"""

    def __init__(self, user: PluginUserContext) -> None:
        self._user = user
        self._service = PluginStorageService(user.plugin_id)
        self.storage = PluginUserStorage(user)

    async def get_run_status(self, session: AsyncSession) -> PluginRunStatus | None:
        """读取本人最近的摘要。关闭插件后仍可读取其已保存摘要。"""
        if get_loaded_plugins().get(self._user.plugin_id) is None:
            raise NotFoundError("插件不存在")
        await UserService().get_active(session, self._user.user_id)
        return await self._read_status(session)

    async def _read_status(self, session: AsyncSession) -> PluginRunStatus | None:
        state = await self._service.get_run_state(session, self._user.user_id)
        if state is None:
            return None
        return PluginRunStatus(
            last_attempt_at=state.last_attempt_at,
            last_success_at=state.last_success_at,
            error_code=state.error_code,
            counts=dict(state.counts),
        )

    async def run_sync(
        self, session: AsyncSession, runtime: RuntimeSettings, callback: PluginSyncCallback
    ) -> PluginRunStatus:
        """执行当前用户的同步，外层事务结束时释放插件和用户对应的锁。

        回调不得提交或回滚传入会话。默认使用保存点，失败时保留安全运行摘要；
        主动使用 plugin_session() 提交的独立阶段会保留。
        """
        if _SYNC_SCOPE in session.info:
            raise RuntimeError("同步回调不能在同一会话上递归启动同步")
        user = self._user
        await _require_enabled(session, user)
        name = f"meridian.plugin_sync.{user.plugin_id}.{user.user_id}"
        if not await session.scalar(_TRY_SYNC_LOCK, {"name": name}):
            raise ConflictError("插件同步已经在运行", reason="plugin_sync_busy")
        await _require_enabled(session, user)

        scope = _SyncScope(user=user)
        session.info[_SYNC_SCOPE] = scope
        try:
            try:
                async with _sync_savepoint(session):
                    counts = await callback(session, user, runtime)
                    await _require_enabled(session, user)
                    await self._service.record_run(
                        session, user.user_id, success=True, counts=counts
                    )
            except _SyncDisabled:
                raise
            except Exception as exc:
                await _require_enabled(session, user)
                log.warning(
                    "meridian.plugins.sync_failed",
                    plugin_id=user.plugin_id,
                    user_id=user.user_id,
                    error_type=type(exc).__name__,
                )
                await self._service.record_run(
                    session, user.user_id, success=False, error_code="sync_failed"
                )
        finally:
            session.info.pop(_SYNC_SCOPE, None)
            if scope.engine is not None:
                await scope.engine.dispose()

        status = await self._read_status(session)
        if status is None:
            raise RuntimeError("插件同步没有生成运行摘要")
        return status
