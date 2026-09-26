"""根据描述符与运行时快照估算下次入队时刻（不读 APScheduler 内存态）。"""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from meridian.core.clock import get_clock
from meridian.core.job_registry import JobDescriptor
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.plugins.context import plugin_is_enabled, plugin_schedule_int
from meridian.plugins.names import plugin_id_from_job_name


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
    plugin_id = plugin_id_from_job_name(descriptor.name)
    if plugin_id is not None:
        if not plugin_is_enabled(plugin_id):
            return None
        if descriptor.default_cron:
            hour, minute = cron_hour_minute(descriptor.default_cron)
            if descriptor.schedule_hour_key is not None:
                cached = plugin_schedule_int(plugin_id, descriptor.schedule_hour_key)
                if cached is not None:
                    hour = cached
            if descriptor.schedule_minute_key is not None:
                cached = plugin_schedule_int(plugin_id, descriptor.schedule_minute_key)
                if cached is not None:
                    minute = cached
            return next_cron_at(hour=hour, minute=minute, tzid=runtime.scheduler.tzid)
        if descriptor.default_interval_seconds is not None:
            seconds = descriptor.default_interval_seconds
            if descriptor.schedule_interval_key is not None:
                cached = plugin_schedule_int(plugin_id, descriptor.schedule_interval_key)
                if cached is not None:
                    seconds = cached
            return get_clock().now() + timedelta(seconds=seconds)
        return None
    jobs = runtime.jobs
    flat = descriptor.name.replace(".", "_")
    enabled = getattr(jobs, f"{flat}_enabled", None)
    if enabled is False:
        return None
    job_hour = getattr(jobs, f"{flat}_hour", None)
    job_minute = getattr(jobs, f"{flat}_minute", None)
    if (
        isinstance(job_hour, int)
        and not isinstance(job_hour, bool)
        and isinstance(job_minute, int)
        and not isinstance(job_minute, bool)
    ):
        return next_cron_at(hour=job_hour, minute=job_minute, tzid=runtime.scheduler.tzid)
    interval = getattr(jobs, f"{flat}_interval_seconds", None)
    if isinstance(interval, int) and not isinstance(interval, bool) and enabled is not False:
        return get_clock().now() + timedelta(seconds=interval)
    return None


def job_enabled(descriptor: JobDescriptor, runtime: RuntimeSettings) -> bool | None:
    """注册表里的 ``*_enabled``；没有该旋钮则 ``None``。插件任务看插件启用旗标。"""
    plugin_id = plugin_id_from_job_name(descriptor.name)
    if plugin_id is not None:
        return plugin_is_enabled(plugin_id)
    enabled = getattr(runtime.jobs, f"{descriptor.name.replace('.', '_')}_enabled", None)
    if isinstance(enabled, bool):
        return enabled
    return None


def cron_hour_minute(expr: str) -> tuple[int, int]:
    """Unix cron 前两段 minute hour → (hour, minute)。仅接受整数段。"""
    parts = expr.split()
    if len(parts) < 2:
        raise TypeError(f"无法解析 cron：{expr!r}")
    minute_raw, hour_raw = parts[0], parts[1]
    try:
        minute = int(minute_raw)
        hour = int(hour_raw)
    except ValueError as exc:
        raise TypeError(f"插件 cron 的 hour/minute 必须是整数：{expr!r}") from exc
    return hour, minute
