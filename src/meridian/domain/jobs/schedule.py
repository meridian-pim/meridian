"""根据描述符与运行时快照估算下次入队时刻（不读 APScheduler 内存态）。"""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from meridian.core.clock import get_clock
from meridian.core.job_registry import JobDescriptor
from meridian.domain.app_settings.runtime import RuntimeSettings


def next_cron_at(*, hour: int, minute: int, tzid: str, now: datetime | None = None) -> datetime:
    """调度器时区下，下一个 hour:minute（含跨日）。"""
    instant = get_clock().now() if now is None else now
    try:
        tz = ZoneInfo(tzid)
    except (ZoneInfoNotFoundError, ValueError):
        tz = ZoneInfo("UTC")
    local = instant.astimezone(tz)
    candidate = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if candidate <= local:
        candidate = candidate + timedelta(days=1)
    return candidate


def next_run_at(descriptor: JobDescriptor, runtime: RuntimeSettings) -> datetime | None:
    """cron / interval 任务的下次入队估算；无调度旋钮或已停用则 ``None``。只读。"""
    jobs = runtime.jobs
    flat = descriptor.name.replace(".", "_")
    enabled = getattr(jobs, f"{flat}_enabled", None)
    if enabled is False:
        return None
    hour = getattr(jobs, f"{flat}_hour", None)
    minute = getattr(jobs, f"{flat}_minute", None)
    if (
        isinstance(hour, int)
        and not isinstance(hour, bool)
        and isinstance(minute, int)
        and not isinstance(minute, bool)
    ):
        return next_cron_at(hour=hour, minute=minute, tzid=runtime.scheduler.tzid)
    interval = getattr(jobs, f"{flat}_interval_seconds", None)
    if isinstance(interval, int) and not isinstance(interval, bool) and enabled is not False:
        return get_clock().now() + timedelta(seconds=interval)
    return None


def job_enabled(descriptor: JobDescriptor, runtime: RuntimeSettings) -> bool | None:
    """注册表里的 ``*_enabled``；没有该旋钮则 ``None``。"""
    enabled = getattr(runtime.jobs, f"{descriptor.name.replace('.', '_')}_enabled", None)
    if isinstance(enabled, bool):
        return enabled
    return None
