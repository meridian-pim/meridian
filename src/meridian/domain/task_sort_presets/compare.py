"""待办多键比较，语义对齐 frontend/src/components/tasks/sort.ts。"""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from meridian.domain.task_sort_presets.schemas import TaskSortKey


class TaskSortable(Protocol):
    id: int
    summary: str | None
    priority: int | None
    instance_start: datetime | str | None
    instance_end: datetime | str | None
    due: datetime | str | None


def _empty(value: object) -> bool:
    return value is None or value == ""


def _field_value(item: TaskSortable, field: str) -> datetime | str | int | None:
    if field == "priority":
        value = item.priority
        return None if value is None or value == 0 else value
    if field == "start":
        value = item.instance_start
        return None if _empty(value) else value
    value = item.instance_end if not _empty(item.instance_end) else item.due
    return None if _empty(value) else value


def compare_tasks(left: TaskSortable, right: TaskSortable, keys: list[TaskSortKey]) -> int:
    """空值最后；priority 0/null 空；asc 数字越小越前；最后 summary 再用 id。"""
    for key in keys:
        a = _field_value(left, key["field"])
        b = _field_value(right, key["field"])
        if a is None and b is None:
            continue
        if a is None:
            return 1
        if b is None:
            return -1
        if a < b:
            cmp = -1
        elif a > b:
            cmp = 1
        else:
            cmp = 0
        if cmp != 0:
            return -cmp if key["dir"] == "desc" else cmp
    sa = left.summary or ""
    sb = right.summary or ""
    if sa != sb:
        return -1 if sa < sb else 1
    return left.id - right.id
