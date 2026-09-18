"""待办多键比较，语义对齐 frontend/src/components/tasks/sort.ts。"""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from meridian.domain.task_sort_presets.schemas import TaskSortKey

type SortScalar = datetime | str | int


class TaskSortable(Protocol):
    @property
    def id(self) -> int | str: ...

    @property
    def summary(self) -> str | None: ...

    @property
    def priority(self) -> int | None: ...

    @property
    def instance_start(self) -> datetime | str | None: ...

    @property
    def instance_end(self) -> datetime | str | None: ...

    @property
    def due(self) -> datetime | str | None: ...


def _empty(value: object) -> bool:
    return value is None or value == ""


def _field_value(item: TaskSortable, field: str) -> SortScalar | None:
    if field == "priority":
        priority = item.priority
        return None if priority is None or priority == 0 else priority
    if field == "start":
        start = item.instance_start
        return None if _empty(start) else start
    end = item.instance_end if not _empty(item.instance_end) else item.due
    return None if _empty(end) else end


def _cmp_scalars(left: SortScalar, right: SortScalar) -> int:
    if isinstance(left, datetime) and isinstance(right, datetime):
        return (left > right) - (left < right)
    if isinstance(left, str) and isinstance(right, str):
        return (left > right) - (left < right)
    if isinstance(left, int) and isinstance(right, int):
        return (left > right) - (left < right)
    left_key = left.isoformat() if isinstance(left, datetime) else str(left)
    right_key = right.isoformat() if isinstance(right, datetime) else str(right)
    return (left_key > right_key) - (left_key < right_key)


def _id_key(value: int | str) -> tuple[int, str]:
    if isinstance(value, int) and not isinstance(value, bool):
        return (0, f"{value:020d}")
    return (1, str(value))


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
        cmp = _cmp_scalars(a, b)
        if cmp != 0:
            return -cmp if key["dir"] == "desc" else cmp
    sa = left.summary or ""
    sb = right.summary or ""
    if sa != sb:
        return -1 if sa < sb else 1
    ka, kb = _id_key(left.id), _id_key(right.id)
    if ka < kb:
        return -1
    if ka > kb:
        return 1
    return 0
