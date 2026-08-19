"""任务下次入队时刻估算。"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from meridian.core.job_registry import JOBS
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
