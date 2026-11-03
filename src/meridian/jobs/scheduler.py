"""APScheduler 装配：cron tick **只入队**，不执行任务本体。

不在启动时补跑错过的 cron（避免测试变慢、避免 TestClient 误触发）。
``settings.scheduler_enabled`` 为假时调用方不应 start。
每个 tick 自开 ``session_scope``，抢不到 advisory lock 则跳过。
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.schedulers.base import STATE_RUNNING
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from meridian.core.config import Settings
from meridian.core.job_registry import JOBS, JobDescriptor
from meridian.core.logging import get_logger
from meridian.db.session import session_scope
from meridian.db.types import JobTrigger
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.jobs.schedule import cron_hour_minute
from meridian.jobs.lock import job_lock
from meridian.plugins.context import plugin_is_enabled, plugin_schedule_int
from meridian.plugins.names import plugin_id_from_job_name

log = get_logger(__name__)

DEFAULT_SHUTDOWN_TIMEOUT = 30.0


class JobScheduler:
    """对 APScheduler 3.x ``AsyncIOScheduler`` 的 async start/stop 包装。

    3.x 的 ``AsyncIOExecutor.shutdown`` 无法真正 ``wait=True``（会直接 cancel
    未完成的 Future）。优雅关闭因此分两步：先 ``pause`` 停止领取新 tick，
    再等本包装记下的在飞计数归零，最后才 ``shutdown(wait=False)``。
    """

    def __init__(self, inner: AsyncIOScheduler) -> None:
        self._inner = inner
        self._in_flight = 0
        self._stopping = False
        self._idle = asyncio.Event()
        self._idle.set()

    def begin_tick(self) -> bool:
        """新 tick 开始。已经在停机则拒绝，调用方应直接返回。"""
        if self._stopping:
            return False
        self._in_flight += 1
        self._idle.clear()
        return True

    def end_tick(self) -> None:
        self._in_flight = max(0, self._in_flight - 1)
        if self._in_flight == 0:
            self._idle.set()

    async def start(self) -> None:
        if not self._inner.running:
            self._inner.start()
            log.info("meridian.jobs.scheduler.started")

    async def stop(
        self, *, wait: bool = True, grace_seconds: float = DEFAULT_SHUTDOWN_TIMEOUT
    ) -> None:
        """停调度器。``wait=True`` 时等到在飞 tick 结束或超过 ``grace_seconds``。"""
        global _active
        self._stopping = True
        if self._inner.running:
            if self._inner.state == STATE_RUNNING:
                self._inner.pause()
            if wait:
                try:
                    async with asyncio.timeout(grace_seconds):
                        await self._idle.wait()
                except TimeoutError:
                    log.warning(
                        "meridian.jobs.scheduler.stop_timeout",
                        in_flight=self._in_flight,
                        grace_seconds=grace_seconds,
                    )
            self._inner.shutdown(wait=False)
            log.info("meridian.jobs.scheduler.stopped", wait=wait, in_flight=self._in_flight)
        if self is _active:
            _active = None

    @property
    def running(self) -> bool:
        return bool(self._inner.running)

    @property
    def in_flight(self) -> int:
        return self._in_flight


# 本进程当前调度器；reschedule_from_runtime 改 cron / interval 只作用于它。
_active: JobScheduler | None = None
_factory: async_sessionmaker[AsyncSession] | None = None
_boot_settings: Settings | None = None


def bind_scheduler_deps(
    settings: Settings,
    factory: async_sessionmaker[AsyncSession],
) -> None:
    """lifespan / create_scheduler 登记本进程 Settings 与 session factory。"""
    global _factory, _boot_settings
    _boot_settings = settings
    _factory = factory


def _flat_job_name(name: str) -> str:
    return name.replace(".", "_")


def _cron_hour_minute(runtime: RuntimeSettings, descriptor: JobDescriptor) -> tuple[int, int]:
    plugin_id = plugin_id_from_job_name(descriptor.name)
    if plugin_id is not None:
        if not descriptor.default_cron:
            raise TypeError(f"{descriptor.name} 没有 default_cron")
        hour, minute = cron_hour_minute(descriptor.default_cron)
        if descriptor.schedule_hour_key is not None:
            cached = plugin_schedule_int(plugin_id, descriptor.schedule_hour_key)
            if cached is not None:
                hour = cached
        if descriptor.schedule_minute_key is not None:
            cached = plugin_schedule_int(plugin_id, descriptor.schedule_minute_key)
            if cached is not None:
                minute = cached
        return hour, minute
    flat = _flat_job_name(descriptor.name)
    hour = getattr(runtime.jobs, f"{flat}_hour")
    minute = getattr(runtime.jobs, f"{flat}_minute")
    if not isinstance(hour, int) or isinstance(hour, bool):
        raise TypeError(f"jobs.{flat}_hour 不是整数")
    if not isinstance(minute, int) or isinstance(minute, bool):
        raise TypeError(f"jobs.{flat}_minute 不是整数")
    return hour, minute


def _interval_seconds(runtime: RuntimeSettings, descriptor: JobDescriptor) -> int:
    plugin_id = plugin_id_from_job_name(descriptor.name)
    if plugin_id is not None:
        seconds = descriptor.default_interval_seconds
        if seconds is None:
            raise TypeError(f"{descriptor.name} 没有 default_interval_seconds")
        if descriptor.schedule_interval_key is not None:
            cached = plugin_schedule_int(plugin_id, descriptor.schedule_interval_key)
            if cached is not None:
                seconds = cached
        return seconds
    flat = _flat_job_name(descriptor.name)
    raw = getattr(runtime.jobs, f"{flat}_interval_seconds", None)
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    seconds = descriptor.default_interval_seconds
    if seconds is None:
        raise TypeError(f"{descriptor.name} 没有 default_interval_seconds")
    return seconds


def create_scheduler(
    settings: Settings,
    session_factory: async_sessionmaker[AsyncSession],
    runtime: RuntimeSettings | None = None,
) -> JobScheduler:
    global _active
    import meridian.jobs.tasks  # noqa: F401

    bind_scheduler_deps(settings, session_factory)
    snapshot = runtime or RuntimeSettings.defaults()
    scheduler = AsyncIOScheduler(timezone=ZoneInfo(snapshot.scheduler.tzid))
    for descriptor in JOBS.scheduled():
        hour, minute = _cron_hour_minute(snapshot, descriptor)
        scheduler.add_job(
            _make_tick(session_factory, descriptor),
            "cron",
            hour=hour,
            minute=minute,
            second=0,
            id=descriptor.name,
            name=descriptor.name,
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=3600,
        )
    for descriptor in JOBS.interval_scheduled():
        seconds = _interval_seconds(snapshot, descriptor)
        scheduler.add_job(
            _make_tick(session_factory, descriptor),
            IntervalTrigger(seconds=seconds, timezone=scheduler.timezone),
            id=descriptor.name,
            name=descriptor.name,
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=3600,
        )
    _active = JobScheduler(scheduler)
    return _active


def get_active_scheduler() -> JobScheduler | None:
    """本进程 ``create_scheduler`` 登记的调度器；``stop`` 后为 ``None``。"""
    return _active


async def rebuild_scheduler(
    *,
    settings: Settings,
    factory: async_sessionmaker[AsyncSession],
    runtime: RuntimeSettings,
) -> JobScheduler | None:
    """停掉当前调度器，按快照的 enabled / tzid 重建。"""
    global _active
    current = _active
    if current is not None:
        await current.stop(wait=False)
    if not settings.scheduler_enabled or not runtime.scheduler.enabled:
        _active = None
        return None
    created = create_scheduler(settings, factory, runtime)
    await created.start()
    return created


async def rebuild_from_bound_deps(runtime: RuntimeSettings) -> JobScheduler | None:
    """after-commit 入口：用 lifespan 绑定的 Settings / factory 重建。"""
    if _boot_settings is None or _factory is None:
        log.warning("meridian.jobs.scheduler.unbound")
        return None
    return await rebuild_scheduler(
        settings=_boot_settings,
        factory=_factory,
        runtime=runtime,
    )


def reschedule_from_runtime(runtime: RuntimeSettings) -> None:
    """按 snapshot 的 hour/minute / interval_seconds 重排本进程 APScheduler。无活动调度器则 warning 并返回。
    时区变更走 ``rebuild_scheduler``，本函数不改 timezone。"""
    import meridian.jobs.tasks  # noqa: F401

    scheduler = _active
    if scheduler is None:
        log.warning("meridian.jobs.scheduler.inactive")
        return
    inner = scheduler._inner
    for descriptor in JOBS.scheduled():
        job_id = descriptor.name
        if inner.get_job(job_id) is None:
            log.warning("meridian.jobs.scheduler.job_missing", job=job_id)
            continue
        hour, minute = _cron_hour_minute(runtime, descriptor)
        inner.reschedule_job(
            job_id,
            trigger=CronTrigger(
                hour=hour,
                minute=minute,
                second=0,
                timezone=inner.timezone,
            ),
        )
    for descriptor in JOBS.interval_scheduled():
        job_id = descriptor.name
        if inner.get_job(job_id) is None:
            log.warning("meridian.jobs.scheduler.job_missing", job=job_id)
            continue
        seconds = _interval_seconds(runtime, descriptor)
        inner.reschedule_job(
            job_id,
            trigger=IntervalTrigger(seconds=seconds, timezone=inner.timezone),
        )


def _make_tick(
    factory: async_sessionmaker[AsyncSession],
    descriptor: JobDescriptor,
) -> Callable[[], Awaitable[None]]:
    async def _tick() -> None:
        scheduler = _active
        if scheduler is None or not scheduler.begin_tick():
            return
        name = descriptor.name
        flat = _flat_job_name(name)
        try:
            async with session_scope(factory) as session:
                from meridian.domain.app_settings.service import AppSettingsService
                from meridian.domain.jobs.service import JobService

                runtime = await AppSettingsService().get_snapshot(session)
                plugin_id = plugin_id_from_job_name(name)
                if plugin_id is not None:
                    if not plugin_is_enabled(plugin_id):
                        return
                else:
                    enabled = getattr(runtime.jobs, f"{flat}_enabled", True)
                    if not enabled:
                        return
                key = f"resource.{descriptor.concurrency_key or name}"
                async with job_lock(session, key) as acquired:
                    if not acquired:
                        log.info("meridian.jobs.skipped", job=name, reason="lock_not_acquired")
                        return
                    log.info("meridian.jobs.tick", job=name)
                    raw_attempts = getattr(
                        runtime.jobs, f"{flat}_max_attempts", descriptor.max_attempts
                    )
                    max_attempts = (
                        raw_attempts
                        if isinstance(raw_attempts, int) and not isinstance(raw_attempts, bool)
                        else descriptor.max_attempts
                    )
                    await JobService().enqueue(
                        session,
                        name,
                        trigger=JobTrigger.CRON,
                        dedupe_key=f"cron:{name}",
                        max_attempts=max_attempts,
                        enqueued_by="cron",
                    )
        finally:
            scheduler.end_tick()

    tick_name = f"job_{_flat_job_name(descriptor.name)}"
    _tick.__name__ = tick_name
    _tick.__qualname__ = tick_name
    return _tick
