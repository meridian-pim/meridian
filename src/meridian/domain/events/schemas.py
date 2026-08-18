"""事件写入 DTO。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from meridian.domain.resources.schemas import PutResult
from meridian.formats.ical.from_fields import UNSET, EventFields, PartialFields, UnsetType

type RecurrenceScope = Literal["this", "this_and_future", "all"]

PartialEventFields = PartialFields

__all__ = [
    "UNSET",
    "EventFields",
    "PartialEventFields",
    "PartialFields",
    "PutResult",
    "RecurrenceScope",
    "SplitResult",
    "UnsetType",
]


@dataclass(frozen=True, slots=True)
class SplitResult:
    original: PutResult
    created: PutResult
