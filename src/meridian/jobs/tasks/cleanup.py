"""每日清理：同步日志、tombstone、可选历史版本、审计日志、错误日志、DAV 调试日志、客户端访问聚合、外部同步运行历史和提醒正文。

事务边界：调用方持有 session；本任务只 flush，不 commit。
``run`` 走任务平台：取消则立即返回；purge 前后各 ``report`` 一次。
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.job_registry import JobDescriptor, register
from meridian.core.logging import get_logger
from meridian.dav.client_stats import flush_client_stats_into
from meridian.db.session import session_scope
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.maintenance.service import CleanupService
from meridian.domain.reminders.outbox import purge_expired_notifications
from meridian.jobs.context import JobContext
from meridian.jobs.handlers import register_handler

log = get_logger(__name__)


async def run_cleanup(session: AsyncSession, runtime: RuntimeSettings) -> None:
    await flush_client_stats_into(session)
    reminder_notifications_deleted = await purge_expired_notifications(session)
    stats = await CleanupService().purge(
        session,
        journal_days=runtime.retention.sync_journal_days,
        tombstone_days=runtime.retention.tombstone_days,
        version_retention_count=runtime.retention.version_count,
        audit_log_days=runtime.retention.audit_log_days,
        error_log_days=runtime.retention.error_log_days,
        dav_debug_log_days=runtime.dav.debug_log_retention_days,
        client_stats_days=runtime.dav.client_stats_retention_days,
        sync_run_history_days=runtime.sync.run_history_retention_days,
    )
    log.info(
        "meridian.jobs.cleanup.done",
        journal_deleted=stats.journal_deleted,
        collections_raised=stats.collections_raised,
        tombstones_deleted=stats.tombstones_deleted,
        versions_trimmed=stats.versions_trimmed,
        audit_deleted=stats.audit_deleted,
        dav_debug_log_deleted=stats.dav_debug_log_deleted,
        client_stats_deleted=stats.client_stats_deleted,
        sync_run_history_deleted=stats.sync_run_history_deleted,
        error_log_deleted=stats.error_log_deleted,
        reminder_notifications_deleted=reminder_notifications_deleted,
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
        description="清理过期同步日志、tombstone、可选历史版本、审计日志、错误日志、DAV 调试日志、客户端访问聚合、外部同步运行历史与提醒正文",
        default_cron="17 4 * * *",
        concurrency_key="cleanup",
        resumable=False,
    )
)
register_handler("cleanup", run)
