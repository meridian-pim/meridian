"""周期扫描服务端提醒并处理提供商 outbox。"""

from __future__ import annotations

from meridian.core.job_registry import JobDescriptor, register
from meridian.core.logging import get_logger
from meridian.db.session import session_scope
from meridian.domain.reminders.outbox import dispatch_pending
from meridian.domain.reminders.scanner import scan_reminders
from meridian.jobs.context import JobContext
from meridian.jobs.handlers import register_handler

log = get_logger(__name__)


async def run(ctx: JobContext) -> None:
    """扫描新提醒，再逐提供商投递 pending 通知。"""
    async with session_scope(ctx.factory) as session:
        queued = await scan_reminders(session)
    delivered = await dispatch_pending(ctx.factory, ctx.runtime)
    log.info(
        "meridian.jobs.reminders.done",
        queued=queued,
        deliveries_claimed=delivered,
    )


register(
    JobDescriptor(
        name="reminders",
        title="提醒扫描与投递",
        description="扫描工时与日历闹钟提醒，并向启用的提供商投递",
        default_interval_seconds=15,
        timeout_seconds=300,
        max_attempts=3,
        concurrency_key="reminders",
        resumable=False,
    )
)
register_handler("reminders", run)
