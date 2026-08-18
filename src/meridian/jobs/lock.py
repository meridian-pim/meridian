"""PostgreSQL session-level advisory lock。

调度 tick 与 worker 执行期共用。``pg_try_advisory_lock`` 绑在连接上，
必须在同一根连接上持有整段临界区（执行期即整个 handler），回池前
``pg_advisory_unlock``。否则下一次从池里拿到这根连接的请求会误以为
自己还持有锁（或一直占着锁）。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.logging import get_logger

log = get_logger(__name__)

LOCK_NAMESPACE = "meridian.jobs"

_TRY = text("SELECT pg_try_advisory_lock(hashtext(:lock_name))")
_UNLOCK = text("SELECT pg_advisory_unlock(hashtext(:lock_name))")


def lock_name(job: str) -> str:
    return f"{LOCK_NAMESPACE}.{job}"


async def try_acquire_advisory_lock(session: AsyncSession, job: str) -> bool:
    """尝试获取 ``hashtext('meridian.jobs.<job>')`` 对应的 session 级锁。"""
    result = await session.execute(_TRY, {"lock_name": lock_name(job)})
    return bool(result.scalar())


async def release_advisory_lock(session: AsyncSession, job: str) -> None:
    """释放本连接上的 advisory lock。失败只记日志，避免掩盖任务本身的异常。"""
    try:
        await session.execute(_UNLOCK, {"lock_name": lock_name(job)})
    except Exception:
        log.exception("meridian.jobs.lock.release_failed", job=job)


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
