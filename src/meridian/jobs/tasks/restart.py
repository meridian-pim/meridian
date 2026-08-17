"""system.restart：先把本次 run 标成功并提交，再按启动期策略发信号。

必须在 SIGTERM 之前 commit。worker 稍后还会 complete，run 已不在 running 则
空操作；也可能先被 SIGTERM 打死 —— 两种都可接受。
"""

from __future__ import annotations

from meridian.core.config import get_settings
from meridian.core.job_registry import JobDescriptor, register
from meridian.core.logging import get_logger
from meridian.db.session import session_scope
from meridian.domain.jobs.service import JobService
from meridian.jobs.context import JobContext
from meridian.jobs.handlers import register_handler
from meridian.jobs.restart import perform_restart

log = get_logger(__name__)


async def run(ctx: JobContext) -> None:
    strategy = get_settings().restart_strategy
    async with session_scope(ctx.factory) as session:
        service = JobService()
        item = await service.get_queue_item(session, ctx.queue_id)
        job_run = await service.get_run(session, ctx.run_id)
        await service.complete(session, item, job_run, stats={"strategy": strategy})
    log.info("meridian.jobs.restart.signalled", strategy=strategy)
    perform_restart(strategy)


register(
    JobDescriptor(
        name="system.restart",
        title="重启进程",
        description="按 RESTART_STRATEGY 优雅退出本进程，或开发模式下 touch `.reload`",
        default_cron=None,
        timeout_seconds=60,
        max_attempts=1,
        resumable=False,
        hidden=False,
        concurrency_key="system.restart",
    )
)
register_handler("system.restart", run)
