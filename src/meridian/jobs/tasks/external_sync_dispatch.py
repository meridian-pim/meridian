"""外部同步调度：列出到期源并入队 ``external_sync``，不跑 SyncEngine。"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import get_clock
from meridian.core.job_registry import JobDescriptor, register
from meridian.core.logging import get_logger
from meridian.db.session import session_scope
from meridian.db.types import JobTrigger
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.external_sources.service import ExternalSourceService
from meridian.domain.jobs.service import JobService
from meridian.jobs.context import JobContext
from meridian.jobs.handlers import register_handler

log = get_logger(__name__)


async def run_dispatch(session: AsyncSession, runtime: RuntimeSettings) -> None:
    """列出到期源并入队 ``external_sync``。调用方持有 session；只 flush。"""
    sources = await ExternalSourceService().list_due(session, runtime=runtime)
    now = get_clock().now()
    stagger = runtime.sync.startup_stagger_seconds
    jobs = JobService()
    queued = 0
    for source in sources:
        run_after = now
        if source.last_sync_at is None and stagger > 0:
            run_after = now + timedelta(seconds=source.id % stagger)
        await jobs.enqueue(
            session,
            "external_sync",
            payload={"source_id": source.id},
            trigger=JobTrigger.CRON,
            dedupe_key=f"external_sync:{source.id}",
            run_after=run_after,
            enqueued_by="cron",
        )
        queued += 1
    log.info("meridian.jobs.external_sync.dispatch", queued=queued)


async def run(ctx: JobContext) -> None:
    if await ctx.should_cancel():
        return
    await ctx.report(0, 1, "starting")
    async with session_scope(ctx.factory) as session:
        await run_dispatch(session, ctx.runtime)
    await ctx.report(1, 1, "done")


register(
    JobDescriptor(
        name="external_sync.dispatch",
        title="外部同步调度",
        description="周期扫描到期的外部 CalDAV 源并入队同步任务",
        default_interval_seconds=60,
        timeout_seconds=300,
        concurrency_key="external_sync.dispatch",
        resumable=False,
    )
)
register_handler("external_sync.dispatch", run)
