"""widget today 待办：无默认预设维持逾期优先，有则按同一套 keys。"""

from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from meridian.api.schemas.tasks import TaskOccurrenceOut
from meridian.api.v1.widget import _deadline, _past_deadline, _widget_tasks
from meridian.domain.task_sort_presets.schemas import TaskSortKey

pytestmark = pytest.mark.unit

_TZ = ZoneInfo("Asia/Shanghai")
_NOW = datetime(2026, 8, 23, 12, 0, tzinfo=_TZ)
_TODAY_START = datetime(2026, 8, 23, 0, 0, tzinfo=_TZ)
_TODAY_END = datetime(2026, 8, 24, 0, 0, tzinfo=_TZ)


def _task(**over: object) -> TaskOccurrenceOut:
    payload: dict[str, object] = {
        "id": 1,
        "uid": "u",
        "collection_id": 1,
        "recurrence_id": None,
        "instance_start": "2026-08-23T09:00:00+08:00",
        "instance_end": "2026-08-23T10:00:00+08:00",
        "summary": "t",
        "status": "NEEDS-ACTION",
        "tags": [],
        "etag": None,
        "location": None,
        "time_type": "zoned",
        "is_all_day": False,
        "tzid": "Asia/Shanghai",
        "is_recurring": False,
        "has_alarms": False,
        "due": None,
        "priority": 5,
        "percent_complete": None,
        "collection_name": None,
        "collection_color": None,
        "undated": False,
    }
    payload.update(over)
    return TaskOccurrenceOut.model_validate(payload)


def _ids(items: list[TaskOccurrenceOut], keys: list[TaskSortKey] | None) -> list[int | str]:
    return [
        item.id
        for item in _widget_tasks(
            items,
            now=_NOW,
            today_start=_TODAY_START,
            today_end=_TODAY_END,
            keys=keys,
        )
    ]


def test_no_keys_keeps_overdue_first() -> None:
    overdue = _task(
        id=1,
        priority=9,
        instance_start="2026-08-22T09:00:00+08:00",
        instance_end="2026-08-22T10:00:00+08:00",
    )
    today_high = _task(id=2, priority=1)
    assert _ids([today_high, overdue], None) == [1, 2]


def test_priority_keys_sort_high_first() -> None:
    overdue_low = _task(
        id=1,
        priority=9,
        instance_start="2026-08-22T09:00:00+08:00",
        instance_end="2026-08-22T10:00:00+08:00",
    )
    today_high = _task(id=2, priority=1)
    keys: list[TaskSortKey] = [{"field": "priority", "dir": "asc"}]
    assert _ids([overdue_low, today_high], keys) == [2, 1]


def test_date_deadline_is_still_current_when_a_timed_task_is_late() -> None:
    """账号全天截止在当日结束，不能排在已过点的定时待办之前。"""
    midnight = _TODAY_START.isoformat()
    daily = _task(
        id=3, is_all_day=True, due=midnight, instance_start=midnight, instance_end=midnight
    )
    timed = _task(
        id=4,
        due="2026-08-23T09:00:00+08:00",
        instance_start="2026-08-23T09:00:00+08:00",
        instance_end="2026-08-23T09:00:00+08:00",
    )
    assert _ids([daily, timed], None) == [4, 3]


def test_changing_offset_and_exact_deadline_boundary() -> None:
    """纽约春季日长 23 小时，纯日期到下一日零点过期，定时到点仍有效。"""
    start = datetime(2026, 3, 8, tzinfo=ZoneInfo("America/New_York"))
    deadline = _deadline(datetime(2026, 3, 8, 5, tzinfo=UTC), all_day=True, today_start=start)
    midnight = datetime(2026, 3, 9, 4, tzinfo=UTC)
    assert deadline == midnight
    assert not _past_deadline(deadline, datetime(2026, 3, 9, 3, 59, tzinfo=UTC), True)
    assert _past_deadline(deadline, midnight, True)
    assert not _past_deadline(midnight, midnight, False)
