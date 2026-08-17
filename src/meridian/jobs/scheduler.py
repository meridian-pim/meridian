"""APScheduler 装配。

不在启动时补跑错过的 cron（避免测试变慢、避免 TestClient 误触发）。
``settings.scheduler_enabled`` 为假时调用方不应 start。
每个 tick 自开 ``session_scope``，抢不到 advisory lock 则跳过。
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from meridian.core.config import Settings
from meridian.core.logging import get_logger
from meridian.db.session import session_scope
from meridian.jobs.lock import job_lock
from meridian.jobs.tasks.cleanup import run_cleanup
from meridian.jobs.tasks.occurrence_window import run_occurrence_window

log = get_logger(__name__)

JobFn = Callable[[AsyncSession, Settings], Awaitable[object]]


class JobScheduler:
    """对 APScheduler 3.x ``AsyncIOScheduler`` 的 async start/stop 包装。"""

    def __init__(self, inner: AsyncIOScheduler) -> None:
        self._inner = inner

    async def start(self) -> None:
        if not self._inner.running:
            self._inner.start()
            log.info("meridian.jobs.scheduler.started")

    async def stop(self) -> None:
        if self._inner.running:
            self._inner.shutdown(wait=False)
            log.info("meridian.jobs.scheduler.stopped")

    @property
    def running(self) -> bool:
        return bool(self._inner.running)


def create_scheduler(
    settings: Settings,
    session_factory: async_sessionmaker[AsyncSession],
) -> JobScheduler:
    scheduler = AsyncIOScheduler(timezone=ZoneInfo(settings.default_tzid))
    scheduler.add_job(
        _make_tick(session_factory, settings, "occurrence_window", run_occurrence_window),
        "cron",
        hour=3,
        minute=17,
        second=0,
        id="occurrence_window",
        name="occurrence_window",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=3600,
    )
    scheduler.add_job(
        _make_tick(session_factory, settings, "cleanup", run_cleanup),
        "cron",
        hour=4,
        minute=17,
        second=0,
        id="cleanup",
        name="cleanup",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=3600,
    )
    return JobScheduler(scheduler)


def _make_tick(
    factory: async_sessionmaker[AsyncSession],
    settings: Settings,
    name: str,
    task: JobFn,
) -> Callable[[], Awaitable[None]]:
    async def _tick() -> None:
        async with session_scope(factory) as session, job_lock(session, name) as acquired:
            if not acquired:
                log.info("meridian.jobs.skipped", job=name, reason="lock_not_acquired")
                return
            log.info("meridian.jobs.tick", job=name)
            await task(session, settings)

    _tick.__name__ = f"job_{name}"
    _tick.__qualname__ = f"job_{name}"
    return _tick
