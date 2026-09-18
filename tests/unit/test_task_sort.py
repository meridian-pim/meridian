"""compare_tasks 与 frontend/src/components/tasks/sort.ts 同语义。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from functools import cmp_to_key

import pytest

from meridian.core.errors import InvalidPayloadError
from meridian.domain.task_sort_presets.compare import compare_tasks
from meridian.domain.task_sort_presets.schemas import TaskSortKey, validate_keys


@dataclass
class SortItem:
    id: int
    summary: str | None = "Item"
    priority: int | None = None
    instance_start: datetime | str | None = None
    instance_end: datetime | str | None = None
    due: datetime | str | None = None


def item(
    *,
    id: int,
    summary: str | None = "Item",
    priority: int | None = None,
    instance_start: datetime | str | None = None,
    instance_end: datetime | str | None = None,
    due: datetime | str | None = None,
) -> SortItem:
    return SortItem(
        id=id,
        summary=summary,
        priority=priority,
        instance_start=instance_start,
        instance_end=instance_end,
        due=due,
    )


def sorted_ids(rows: list[SortItem], keys: list[TaskSortKey]) -> list[int]:
    def cmp(left: SortItem, right: SortItem) -> int:
        return compare_tasks(left, right, keys)

    return [row.id for row in sorted(rows, key=cmp_to_key(cmp))]


STACK: list[TaskSortKey] = [
    {"field": "priority", "dir": "asc"},
    {"field": "start", "dir": "asc"},
    {"field": "end", "dir": "asc"},
]


def test_priority_then_start_then_end() -> None:
    high_late = item(
        id=1,
        priority=1,
        instance_start="2026-08-20T00:00:00+00:00",
        instance_end="2026-08-21T00:00:00+00:00",
    )
    high_early_late_end = item(
        id=2,
        priority=1,
        instance_start="2026-08-19T00:00:00+00:00",
        instance_end="2026-08-21T00:00:00+00:00",
    )
    low = item(id=3, priority=9, instance_start="2026-08-01T00:00:00+00:00")
    high_no_start = item(
        id=4,
        priority=1,
        instance_start=None,
        instance_end="2026-08-10T00:00:00+00:00",
    )
    high_early_early_end = item(
        id=5,
        priority=1,
        instance_start="2026-08-19T00:00:00+00:00",
        instance_end="2026-08-20T00:00:00+00:00",
    )
    assert sorted_ids(
        [low, high_no_start, high_late, high_early_late_end, high_early_early_end],
        STACK,
    ) == [5, 2, 1, 4, 3]


def test_nulls_last_priority_zero_and_start() -> None:
    mid = item(id=1, priority=5, instance_start="2026-08-19T00:00:00+00:00")
    no_priority = item(id=2, priority=None, instance_start="2026-08-01T00:00:00+00:00")
    zero_priority = item(id=3, priority=0, instance_start="2026-08-01T00:00:00+00:00")
    no_start = item(id=4, priority=5, instance_start=None)
    keys_p: list[TaskSortKey] = [{"field": "priority", "dir": "asc"}]
    keys_s: list[TaskSortKey] = [{"field": "start", "dir": "asc"}]
    assert sorted_ids([no_priority, mid], keys_p) == [1, 2]
    assert sorted_ids([zero_priority, mid], keys_p) == [1, 3]
    assert sorted_ids([no_start, mid], keys_s) == [1, 4]


def test_desc_reverses_non_null_nulls_still_last() -> None:
    high = item(id=1, priority=1)
    low = item(id=2, priority=9)
    empty = item(id=3, priority=None)
    keys: list[TaskSortKey] = [{"field": "priority", "dir": "desc"}]
    assert sorted_ids([empty, high, low], keys) == [2, 1, 3]


def test_end_falls_back_to_due() -> None:
    with_end = item(id=1, instance_end="2026-08-10T00:00:00+00:00", due="2026-08-01T00:00:00+00:00")
    due_only = item(id=2, instance_end=None, due="2026-08-05T00:00:00+00:00")
    keys: list[TaskSortKey] = [{"field": "end", "dir": "asc"}]
    assert sorted_ids([with_end, due_only], keys) == [2, 1]


def test_tie_breaks_on_summary_then_id() -> None:
    a = item(id=2, summary="b", priority=1)
    b = item(id=1, summary="a", priority=1)
    c = item(id=3, summary="a", priority=1)
    keys: list[TaskSortKey] = [{"field": "priority", "dir": "asc"}]
    assert sorted_ids([a, c, b], keys) == [1, 3, 2]


def test_validate_keys_rejects_bad_payload() -> None:
    with pytest.raises(InvalidPayloadError):
        validate_keys([{"field": "nope", "dir": "asc"}])
    with pytest.raises(InvalidPayloadError):
        validate_keys(
            [
                {"field": "priority", "dir": "asc"},
                {"field": "start", "dir": "asc"},
                {"field": "end", "dir": "asc"},
                {"field": "priority", "dir": "desc"},
            ]
        )
    with pytest.raises(InvalidPayloadError):
        validate_keys([{"field": "priority", "dir": "asc"}, {"field": "priority", "dir": "desc"}])
    assert validate_keys([{"field": "priority", "dir": "asc"}]) == [
        {"field": "priority", "dir": "asc"}
    ]
