"""PostgreSQL session-level advisory lock。

调度 tick 与 worker 执行期共用资源锁；worker 还用共享/排它锁表达并行策略。
session 级锁绑定在物理连接上，必须由同一连接持有并在归还连接池前解锁。
执行期使用显式 AsyncConnection，在 handler 前提交事务但继续占有连接，避免长任务留下
idle-in-transaction，也避免提交后从连接池换到另一条连接而泄漏 advisory lock。
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

from meridian.core.job_registry import JobDescriptor, resolve_concurrency_key
from meridian.core.logging import get_logger

log = get_logger(__name__)

LOCK_NAMESPACE = "meridian.jobs"

_TRY = text("SELECT pg_try_advisory_lock(hashtext(:lock_name))")
_UNLOCK = text("SELECT pg_advisory_unlock(hashtext(:lock_name))")
_TRY_SHARED = text("SELECT pg_try_advisory_lock_shared(hashtext(:lock_name))")
_UNLOCK_SHARED = text("SELECT pg_advisory_unlock_shared(hashtext(:lock_name))")


def lock_name(job: str) -> str:
    return f"{LOCK_NAMESPACE}.{job}"


async def try_acquire_advisory_lock(session: AsyncSession | AsyncConnection, job: str) -> bool:
    """尝试获取 ``hashtext('meridian.jobs.<job>')`` 对应的 session 级锁。"""
    result = await session.execute(_TRY, {"lock_name": lock_name(job)})
    return bool(result.scalar())


async def release_advisory_lock(session: AsyncSession | AsyncConnection, job: str) -> None:
    """释放本连接上的 advisory lock；解锁异常时废弃连接以避免锁泄漏。"""
    try:
        result = await session.execute(_UNLOCK, {"lock_name": lock_name(job)})
        if not result.scalar():
            log.error("meridian.jobs.lock.not_held", job=job)
    except Exception:
        log.exception("meridian.jobs.lock.release_failed", job=job)
        await session.invalidate()


async def try_acquire_shared_advisory_lock(
    session: AsyncSession | AsyncConnection, job: str
) -> bool:
    """尝试获取共享 session 级 advisory lock。"""
    result = await session.execute(_TRY_SHARED, {"lock_name": lock_name(job)})
    return bool(result.scalar())


async def release_shared_advisory_lock(session: AsyncSession | AsyncConnection, job: str) -> None:
    """释放本连接上的共享 advisory lock；异常时废弃连接以避免锁泄漏。"""
    try:
        result = await session.execute(_UNLOCK_SHARED, {"lock_name": lock_name(job)})
        if not result.scalar():
            log.error("meridian.jobs.lock.not_held", job=job, shared=True)
    except Exception:
        log.exception("meridian.jobs.lock.release_failed", job=job, shared=True)
        await session.invalidate()


@asynccontextmanager
async def job_lock(session: AsyncSession, job: str) -> AsyncIterator[bool]:
    """持有锁时 yield True；未抢到则 yield False 且不解锁。"""
    acquired = await try_acquire_advisory_lock(session, job)
    if not acquired:
        yield False
        return
    try:
        yield True
    finally:
        await release_advisory_lock(session, job)


@dataclass(frozen=True, slots=True)
class ExecutionLockAttempt:
    """任务启动锁检查结果；失败时包含进入 waiting 或重试的原因。"""

    acquired: bool
    reason: str | None = None
    key: str | None = None


@asynccontextmanager
async def execution_locks(
    session: AsyncSession | AsyncConnection,
    descriptor: JobDescriptor,
    payload: Mapping[str, object],
    *,
    worker_concurrency: int,
    include_resource_lock: bool = True,
) -> AsyncIterator[ExecutionLockAttempt]:
    """按全局模式、同类容量、资源键的顺序持锁执行任务。

    ``include_resource_lock=False`` 用于探测 waiting 项是否可回到 pending；
    资源键冲突仍交给执行阶段的 ``lock_retry_seconds`` 处理。
    """
    acquired: list[tuple[str, bool]] = []

    async def acquire(name: str, *, shared: bool = False) -> bool:
        ok = (
            await try_acquire_shared_advisory_lock(session, name)
            if shared
            else await try_acquire_advisory_lock(session, name)
        )
        if ok:
            acquired.append((name, shared))
        return ok

    try:
        if not await acquire("worker.parallelism", shared=descriptor.parallel):
            yield ExecutionLockAttempt(False, "global_exclusive", "worker.parallelism")
            return

        slot_limit = min(descriptor.max_concurrent_runs, max(worker_concurrency, 1))
        slot_acquired = False
        for slot in range(slot_limit):
            if await acquire(f"capacity.{descriptor.name}.{slot}"):
                slot_acquired = True
                break
        if not slot_acquired:
            yield ExecutionLockAttempt(False, "max_concurrent_runs", descriptor.name)
            return

        if include_resource_lock:
            resource_key = resolve_concurrency_key(descriptor, payload)
            if not await acquire(f"resource.{resource_key}"):
                yield ExecutionLockAttempt(False, "concurrency_key", resource_key)
                return

        yield ExecutionLockAttempt(True)
    finally:
        for name, shared in reversed(acquired):
            if shared:
                await release_shared_advisory_lock(session, name)
            else:
                await release_advisory_lock(session, name)
