"""任务执行上下文。

进度、断点、取消探测都走独立短事务，主工作 session 回滚也丢不掉。
"""

from __future__ import annotations

from contextlib import AbstractAsyncContextManager

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from meridian.core.job_registry import JobDescriptor
from meridian.db.session import session_scope
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.jobs.service import JobService


class JobContext:
    """handler 入参。``runtime`` 每次访问都重新取快照，长任务能看到配置变更。"""

    def __init__(
        self,
        *,
        factory: async_sessionmaker[AsyncSession],
        run_id: int,
        queue_id: int,
        worker_id: str,
        job_name: str,
        payload: dict[str, object],
        descriptor: JobDescriptor,
    ) -> None:
        self.factory = factory
        self.run_id = run_id
        self.queue_id = queue_id
        self.worker_id = worker_id
        self.job_name = job_name
        self.payload = payload
        raw_resume = payload.get("_resume")
        self.resume_from: dict[str, object] | None = (
            raw_resume if isinstance(raw_resume, dict) else None
        )
        self.descriptor = descriptor

    @property
    def runtime(self) -> RuntimeSettings:
        """每次访问 ``cached_snapshot()``，长任务能看到配置变更。"""
        from meridian.domain.app_settings.service import cached_snapshot

        return cached_snapshot()

    def session(self) -> AbstractAsyncContextManager[AsyncSession]:
        """为每页用户或单个用户的处理打开独立事务。"""
        return session_scope(self.factory)

    async def report(self, done: int, total: int, msg: str = "") -> None:
        """独立短事务写 job_runs.progress。主工作 session 回滚也丢不掉。"""
        async with session_scope(self.factory) as session:
            await JobService().save_progress(
                session,
                self.run_id,
                {"done": done, "total": total, "msg": msg},
            )

    async def checkpoint(self, data: dict[str, object]) -> None:
        """独立短事务写 job_runs.checkpoint。"""
        async with session_scope(self.factory) as session:
            await JobService().save_checkpoint(session, self.run_id, data)

    async def should_cancel(self) -> bool:
        """独立短事务读 job_queue.cancel_requested_at。"""
        async with session_scope(self.factory) as session:
            return await JobService().cancel_requested(session, self.queue_id)
