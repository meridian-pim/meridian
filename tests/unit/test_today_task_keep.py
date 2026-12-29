"""今日视图 keep_today_occurrence：逾期 / 今日重叠 / 无日期。"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from meridian.api.v1.tasks import keep_today_occurrence

pytestmark = pytest.mark.unit

_TZ = ZoneInfo("Asia/Shanghai")
TODAY_START = datetime(2026, 8, 21, tzinfo=_TZ)
TODAY_END = TODAY_START + timedelta(days=1)


def _row(start: datetime | None = None, end: datetime | None = None) -> SimpleNamespace:
    return SimpleNamespace(instance_start=start, instance_end=end)


def _packed(
    *,
    status: str | None = "NEEDS-ACTION",
    percent_complete: int | None = 0,
) -> dict[str, Any]:
    return {"status": status, "percent_complete": percent_complete}


def _keep(row: SimpleNamespace, packed: dict[str, Any] | None) -> bool:
    return keep_today_occurrence(row, packed, today_start=TODAY_START, today_end=TODAY_END)


def test_undated_incomplete_kept_completed_dropped() -> None:
    undated = _row()
    assert _keep(undated, _packed()) is True
    assert _keep(undated, _packed(status="COMPLETED", percent_complete=100)) is False
    assert _keep(undated, _packed(status="NEEDS-ACTION", percent_complete=100)) is False


def test_zero_length_at_today_midnight_is_in_today() -> None:
    row = _row(TODAY_START, TODAY_START)
    assert _keep(row, _packed()) is True
    assert _keep(row, _packed(status="COMPLETED", percent_complete=100)) is True


def test_overdue_incomplete_kept_completed_dropped() -> None:
    marker = TODAY_START - timedelta(days=1)
    row = _row(marker, marker)
    assert _keep(row, _packed()) is True
    assert _keep(row, _packed(status="COMPLETED", percent_complete=100)) is False
    spanned = _row(TODAY_START - timedelta(days=3), TODAY_START - timedelta(days=1))
    assert _keep(spanned, _packed()) is True
    assert _keep(spanned, _packed(status="COMPLETED")) is False


def test_tomorrow_dropped() -> None:
    row = _row(TODAY_END, TODAY_END)
    assert _keep(row, _packed()) is False
    later = _row(TODAY_END + timedelta(hours=9), TODAY_END + timedelta(hours=10))
    assert _keep(later, _packed()) is False


def test_due_today_morning_is_today_not_overdue() -> None:
    start = TODAY_START + timedelta(hours=9)
    row = _row(start, start)
    assert _keep(row, _packed()) is True
    assert _keep(row, _packed(status="COMPLETED", percent_complete=100)) is True


def test_cancelled_always_dropped() -> None:
    packed = _packed(status="CANCELLED")
    assert _keep(_row(), packed) is False
    assert _keep(_row(TODAY_START, TODAY_START), packed) is False
    overdue = TODAY_START - timedelta(hours=5)
    assert _keep(_row(overdue, overdue), packed) is False


def test_keep_today_includes_due_on_earlier_instance() -> None:
    """起止在昨天但今天截止的完成项在今日视图中仍可见。"""
    yesterday = TODAY_START - timedelta(days=1)
    row = _row(yesterday, yesterday)
    assert _keep(row, _packed(status="COMPLETED")) is False
    row.due_utc = TODAY_START + timedelta(hours=9)
    assert _keep(row, _packed(status="COMPLETED")) is True
