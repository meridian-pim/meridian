"""每日清理：同步日志、tombstone、可选历史版本、审计日志。

事务边界：调用方持有 session；本任务只 flush，不 commit。
``run`` 走任务平台：取消则立即返回；purge 前后各 ``report`` 一次。
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.job_registry import JobDescriptor, register
from meridian.core.logging import get_logger
from meridian.db.session import session_scope
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.maintenance.service import CleanupService
from meridian.jobs.context import JobContext
from meridian.jobs.handlers import register_handler

log = get_logger(__name__)


async def run_cleanup(session: AsyncSession, runtime: RuntimeSettings) -> None:
    stats = await CleanupService().purge(
        session,
        journal_days=runtime.retention.sync_journal_days,
        tombstone_days=runtime.retention.tombstone_days,
        version_retention_count=runtime.retention.version_count,
        audit_log_days=runtime.retention.audit_log_days,
    )
    log.info(
        "meridian.jobs.cleanup.done",
        journal_deleted=stats.journal_deleted,
        collections_raised=stats.collections_raised,
        tombstones_deleted=stats.tombstones_deleted,
        versions_trimmed=stats.versions_trimmed,
        audit_deleted=stats.audit_deleted,
    )


async def run(ctx: JobContext) -> None:
    if await ctx.should_cancel():
        return
    await ctx.report(0, 1, "starting")
    async with session_scope(ctx.factory) as session:
        await run_cleanup(session, ctx.runtime)
    await ctx.report(1, 1, "done")


register(
    JobDescriptor(
        name="cleanup",
        title="清理",
        description="清理过期同步日志、tombstone、可选历史版本与审计日志",
        default_cron="17 4 * * *",
        concurrency_key="cleanup",
        resumable=False,
    )
)
register_handler("cleanup", run)
