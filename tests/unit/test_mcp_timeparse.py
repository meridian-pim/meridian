"""相对时间解析。"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from meridian.core.clock import FrozenClock, reset_clock, set_clock
from meridian.core.errors import InvalidPayloadError
from meridian.mcp.timeparse import (
    infer_time_type,
    parse_create_temporal,
    parse_optional_range,
    parse_time_range,
)

pytestmark = pytest.mark.unit

_TZ = "Asia/Shanghai"


@pytest.fixture
def frozen(frozen_clock: FrozenClock) -> Iterator[FrozenClock]:
    previous = set_clock(frozen_clock)
    yield frozen_clock
    set_clock(previous)
    reset_clock()


def test_today_and_tomorrow(frozen: FrozenClock) -> None:
    start, end = parse_time_range("today", _TZ)
    assert start.isoformat() == "2026-08-17T00:00:00+08:00"
    assert end.isoformat() == "2026-08-18T00:00:00+08:00"
    start, end = parse_time_range("tomorrow", _TZ)
    assert start.isoformat() == "2026-08-18T00:00:00+08:00"
    assert end.isoformat() == "2026-08-19T00:00:00+08:00"


def test_this_week_respects_week_start(frozen: FrozenClock) -> None:
    # 2026-08-17 is Monday. week_start=1 → that Monday.
    start, end = parse_time_range("this week", _TZ, week_start=1)
    assert start.date().isoformat() == "2026-08-17"
    assert (end - start) == timedelta(days=7)
    # week_start=7 (Sunday) → previous Sunday 2026-08-16
    start, _end = parse_time_range("this week", _TZ, week_start=7)
    assert start.date().isoformat() == "2026-08-16"


def test_next_n_days(frozen: FrozenClock) -> None:
    start, end = parse_time_range("next 7 days", _TZ)
    assert start.isoformat() == "2026-08-17T00:00:00+08:00"
    assert end.isoformat() == "2026-08-24T00:00:00+08:00"


def test_iso_date_and_datetime(frozen: FrozenClock) -> None:
    start, end = parse_time_range("2026-09-01", _TZ)
    assert start.isoformat() == "2026-09-01T00:00:00+08:00"
    assert end.isoformat() == "2026-09-02T00:00:00+08:00"
    start, end = parse_time_range("2026-09-01T15:00:00+08:00", _TZ)
    assert start == datetime(2026, 9, 1, 15, tzinfo=ZoneInfo(_TZ))
    assert end == start + timedelta(seconds=1)


def test_optional_range_fills_end_from_phrase(frozen: FrozenClock) -> None:
    start, end = parse_optional_range("today", None, _TZ)
    assert start is not None and end is not None
    assert (end - start) == timedelta(days=1)
    start, end = parse_optional_range("2026-09-01", None, _TZ)
    assert start is not None and end is not None
    assert start.isoformat() == "2026-09-01T00:00:00+08:00"
    assert (end - start) == timedelta(days=1)


def test_rejects_garbage(frozen: FrozenClock) -> None:
    with pytest.raises(InvalidPayloadError):
        parse_time_range("whenever", _TZ)


def test_parse_create_temporal_keeps_all_day_dates(frozen: FrozenClock) -> None:
    del frozen
    value = parse_create_temporal("2026-09-01", _TZ)
    assert value.isoformat() == "2026-09-01"
    instant = parse_create_temporal("2026-09-01T15:00:00+08:00", _TZ)
    assert isinstance(instant, datetime)
    assert infer_time_type(value, _TZ) == "date"
    assert infer_time_type(instant, _TZ) == "zoned"
