"""待办排序键校验，与 frontend/src/components/tasks/sort.ts 同一字段名。"""

from __future__ import annotations

from typing import Literal, TypedDict

from meridian.core.errors import InvalidPayloadError

SortField = Literal["priority", "start", "end"]
SortDir = Literal["asc", "desc"]

_FIELDS = frozenset({"priority", "start", "end"})
_DIRS = frozenset({"asc", "desc"})
_MAX_KEYS = 3


class TaskSortKey(TypedDict):
    field: SortField
    dir: SortDir


def validate_keys(raw: object) -> list[TaskSortKey]:
    """校验 keys。非法 → InvalidPayloadError。"""
    if not isinstance(raw, list):
        raise InvalidPayloadError("keys 必须是数组")
    if len(raw) > _MAX_KEYS:
        raise InvalidPayloadError("keys 最多 3 条")
    seen: set[str] = set()
    keys: list[TaskSortKey] = []
    for item in raw:
        if not isinstance(item, dict):
            raise InvalidPayloadError("keys 项必须是对象")
        field = item.get("field")
        direction = item.get("dir")
        if field not in _FIELDS or direction not in _DIRS:
            raise InvalidPayloadError("keys 的 field / dir 非法")
        if field in seen:
            raise InvalidPayloadError("keys 字段不能重复")
        seen.add(field)
        keys.append({"field": field, "dir": direction})
    return keys
