"""覆盖层 DTO。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from meridian.db.types import OverlayKind, OverlayScope

type OverlayState = Literal["none", "patch", "hide", "add"]

__all__ = [
    "OverlayKind",
    "OverlayOccurrenceIn",
    "OverlayOccurrenceOut",
    "OverlayRow",
    "OverlayScope",
    "OverlayState",
]


@dataclass(frozen=True, slots=True)
class OverlayRow:
    id: int
    collection_id: int
    uid: str
    resource_id: int | None
    kind: OverlayKind
    scope: OverlayScope
    recurrence_id: str | None
    range_start: datetime | None
    patch: dict[str, object]
    overlay_rev: int
    updated_at: datetime | None = None


@dataclass(slots=True)
class OverlayView:
    """同一快照中的 UID 覆盖行和视图修订号。"""

    rows: list[OverlayRow] = field(default_factory=list)
    revision: int = 0


@dataclass(frozen=True, slots=True)
class OverlayOccurrenceIn:
    collection_id: int
    uid: str
    resource_id: int | None
    recurrence_id: str | None
    instance_start: datetime
    instance_end: datetime
    summary: str | None = None
    description: str | None = None
    location: str | None = None
    status: str | None = None
    percent_complete: int | None = None
    priority: int | None = None
    due_utc: datetime | None = None
    etag: str | None = None
    component_type: str = "VEVENT"
    instance_start_local: datetime | None = None
    is_all_day: bool = False


@dataclass(frozen=True, slots=True)
class OverlayOccurrenceOut:
    collection_id: int
    uid: str
    resource_id: int | None
    recurrence_id: str | None
    instance_start: datetime
    instance_end: datetime
    summary: str | None
    description: str | None
    location: str | None
    status: str | None
    percent_complete: int | None
    priority: int | None
    due_utc: datetime | None
    etag: str | None
    component_type: str
    overlay: OverlayState
    overlay_rev: int
    view_etag: str
    patch: dict[str, object] = field(default_factory=dict)
    instance_start_local: datetime | None = None
    is_all_day: bool = False
