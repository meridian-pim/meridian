"""配置变更后的 on_change 动作。

重建投影与清理改为入队，与 cron 共用一条执行路径（只 flush，随设置写入一起提交）。
进程状态（限流器、调度器、日志）必须在 commit 之后改，避免回滚后状态已变。
"""

from __future__ import annotations

from typing import assert_never

from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.settings_registry import OnChange
from meridian.domain.app_settings.runtime import RuntimeSettings


async def dispatch_on_change(
    session: AsyncSession, action: OnChange, runtime: RuntimeSettings
) -> None:
    """按描述符的 on_change 执行副作用。``NONE`` 为空操作。"""
    if action is OnChange.NONE:
        return
    if action is OnChange.REINDEX_OCCURRENCES or action is OnChange.RUN_CLEANUP:
        import meridian.jobs.tasks
        from meridian.db.types import JobTrigger
        from meridian.domain.jobs.service import JobService

        if action is OnChange.REINDEX_OCCURRENCES:
            await JobService().enqueue(
                session,
                "occurrence_window",
                payload={"_trigger": JobTrigger.ON_CHANGE},
                trigger=JobTrigger.ON_CHANGE,
                dedupe_key="on_change:occurrence_window",
                max_attempts=runtime.jobs.occurrence_window_max_attempts,
                enqueued_by="on_change",
            )
            return
        await JobService().enqueue(
            session,
            "cleanup",
            payload={"_trigger": JobTrigger.ON_CHANGE},
            trigger=JobTrigger.ON_CHANGE,
            dedupe_key="on_change:cleanup",
            max_attempts=runtime.jobs.cleanup_max_attempts,
            enqueued_by="on_change",
        )
        return
    if action is OnChange.REGENERATE_HIGHLIGHTS:
        import meridian.jobs.tasks  # noqa: F401
        from meridian.db.types import JobTrigger
        from meridian.domain.jobs.service import JobService

        await JobService().enqueue(
            session,
            "highlights",
            payload={"_trigger": JobTrigger.ON_CHANGE},
            trigger=JobTrigger.ON_CHANGE,
            dedupe_key="on_change:highlights",
            max_attempts=runtime.jobs.highlights_max_attempts,
            enqueued_by="on_change",
        )
        return
    if action is OnChange.RESET_RATE_LIMITER:
        from meridian.domain.resources.service import queue_after_commit

        async def _reset_limiter_hook() -> None:
            from meridian.dav.auth import reset_limiter

            reset_limiter()

        queue_after_commit(session, _reset_limiter_hook)
        return
    if action is OnChange.RESCHEDULE_JOBS:
        from meridian.domain.resources.service import queue_after_commit

        async def _reschedule_hook() -> None:
            from meridian.jobs.scheduler import reschedule_from_runtime

            reschedule_from_runtime(runtime)

        queue_after_commit(session, _reschedule_hook)
        return
    if action is OnChange.RECONFIGURE_LOGGING:
        from meridian.domain.resources.service import queue_after_commit

        async def _reconfigure_logging_hook() -> None:
            from meridian.core.logging import configure_logging

            configure_logging(
                log_level=runtime.logging.level,
                log_format=runtime.logging.format,
            )

        queue_after_commit(session, _reconfigure_logging_hook)
        return
    if action is OnChange.REBUILD_SCHEDULER:
        from meridian.domain.resources.service import queue_after_commit

        async def _rebuild_scheduler_hook() -> None:
            from meridian.jobs.scheduler import rebuild_from_bound_deps

            await rebuild_from_bound_deps(runtime)

        queue_after_commit(session, _rebuild_scheduler_hook)
        return
    assert_never(action)
