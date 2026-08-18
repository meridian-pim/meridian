"""待办写入 DTO。"""

from __future__ import annotations

from meridian.domain.events.schemas import RecurrenceScope, SplitResult
from meridian.formats.ical.from_fields import UNSET, PartialFields, TaskFields, UnsetType

PartialTaskFields = PartialFields

__all__ = [
    "UNSET",
    "PartialFields",
    "PartialTaskFields",
    "RecurrenceScope",
    "SplitResult",
    "TaskFields",
    "UnsetType",
]
