"""任务下次入队时刻估算。"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from meridian.core.job_registry import JOBS, JobDescriptor
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.jobs.schedule import next_cron_at, next_run_at

pytestmark = pytest.mark.unit

_SHANGHAI = ZoneInfo("Asia/Shanghai")


def test_next_cron_later_today() -> None:
    now = datetime(2026, 8, 17, 10, 45, tzinfo=_SHANGHAI)
    got = next_cron_at(hour=15, minute=0, tzid="Asia/Shanghai", now=now)
    assert got == datetime(2026, 8, 17, 15, 0, tzinfo=_SHANGHAI)


def test_next_cron_rolls_to_tomorrow() -> None:
    now = datetime(2026, 8, 17, 10, 45, tzinfo=_SHANGHAI)
    got = next_cron_at(hour=3, minute=17, tzid="Asia/Shanghai", now=now)
    assert got == datetime(2026, 8, 18, 3, 17, tzinfo=_SHANGHAI)


def test_next_run_at_cleanup_when_enabled() -> None:
    import meridian.jobs.tasks  # noqa: F401

    runtime = RuntimeSettings.defaults()
    cleanup = JOBS.get("cleanup")
    got = next_run_at(cleanup, runtime)
    assert got is not None
    assert got.hour == runtime.jobs.cleanup_hour
    assert got.minute == runtime.jobs.cleanup_minute


def test_plugin_cron_uses_cached_schedule() -> None:
    from meridian.jobs.scheduler import _cron_hour_minute
    from meridian.plugins.context import (
        clear_plugin_schedule_cache,
        remember_plugin_schedule,
    )

    clear_plugin_schedule_cache()
    try:
        descriptor = JobDescriptor(
            name="plugin.probe.tick",
            title="Tick",
            description="tick",
            default_cron="17 2 * * *",
            schedule_hour_key="tick_hour",
            schedule_minute_key="tick_minute",
        )
        runtime = RuntimeSettings.defaults()
        assert _cron_hour_minute(runtime, descriptor) == (2, 17)
        remember_plugin_schedule("probe", "tick_hour", 5)
        assert _cron_hour_minute(runtime, descriptor) == (5, 17)
        remember_plugin_schedule("probe", "tick_minute", 30)
        assert _cron_hour_minute(runtime, descriptor) == (5, 30)
    finally:
        clear_plugin_schedule_cache()


def test_plugin_interval_uses_cached_schedule() -> None:
    from meridian.jobs.scheduler import _interval_seconds
    from meridian.plugins.context import (
        clear_plugin_schedule_cache,
        remember_plugin_schedule,
    )

    clear_plugin_schedule_cache()
    try:
        descriptor = JobDescriptor(
            name="plugin.probe.poll",
            title="Poll",
            description="poll",
            default_interval_seconds=300,
            schedule_interval_key="poll_interval",
        )
        runtime = RuntimeSettings.defaults()
        assert _interval_seconds(runtime, descriptor) == 300
        remember_plugin_schedule("probe", "poll_interval", 120)
        assert _interval_seconds(runtime, descriptor) == 120
    finally:
        clear_plugin_schedule_cache()


def test_next_run_at_plugin_uses_cached_schedule() -> None:
    from meridian.plugins.context import (
        clear_plugin_schedule_cache,
        remember_plugin_schedule,
    )

    clear_plugin_schedule_cache()
    try:
        descriptor = JobDescriptor(
            name="plugin.probe.tick",
            title="Tick",
            description="tick",
            default_cron="17 2 * * *",
            schedule_hour_key="tick_hour",
            schedule_minute_key="tick_minute",
        )
        runtime = RuntimeSettings.defaults()
        remember_plugin_schedule("probe", "tick_hour", 5)
        remember_plugin_schedule("probe", "tick_minute", 30)
        got = next_run_at(descriptor, runtime)
        assert got is not None
        assert got.hour == 5
        assert got.minute == 30
    finally:
        clear_plugin_schedule_cache()
