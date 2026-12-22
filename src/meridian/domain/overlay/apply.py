"""覆盖层纯函数：匹配窗口、字段赢、合成 ETag。不碰数据库。"""

from __future__ import annotations

import copy
import hashlib
from datetime import UTC, datetime
from typing import Any, assert_never

from meridian.db.types import OverlayKind, OverlayScope
from meridian.domain.overlay.schemas import (
    OverlayOccurrenceIn,
    OverlayOccurrenceOut,
    OverlayRow,
    OverlayState,
)
from meridian.formats.ical.from_fields import UNSET, PartialFields, apply_partial
from meridian.formats.ical.structure import CalComponent

_TEXT_FIELDS = ("summary", "description", "location", "status")
_SPECIFICITY = {
    OverlayScope.ALL: 0,
    OverlayScope.THIS_AND_FUTURE: 1,
    OverlayScope.THIS: 2,
}


def view_etag(original_etag: str | None, overlay_rev: int) -> str:
    """原文 etag 与 overlay 代数合成；无覆盖时原样返回原文 etag。"""
    if overlay_rev <= 0:
        return original_etag or '""'
    payload = f"{original_etag or ''}:{overlay_rev}".encode()
    digest = hashlib.sha256(payload).hexdigest()[:32]
    return f'"{digest}"'


def row_matches(occurrence: OverlayOccurrenceIn, row: OverlayRow) -> bool:
    if row.collection_id != occurrence.collection_id or row.uid != occurrence.uid:
        return False
    if row.kind == OverlayKind.ADD:
        return False
    if row.scope == OverlayScope.ALL:
        return True
    if row.scope == OverlayScope.THIS:
        return (row.recurrence_id or None) == (occurrence.recurrence_id or None)
    if row.scope == OverlayScope.THIS_AND_FUTURE:
        if row.range_start is None:
            return False
        return occurrence.instance_start >= row.range_start
    assert_never(row.scope)


def merge_patches(rows: list[OverlayRow]) -> tuple[dict[str, object], int]:
    """按特异性从低到高叠补丁；同特异性 overlay_rev 更大的后写。返回 (patch, max_rev)。"""
    ordered = sorted(
        rows,
        key=lambda row: (_SPECIFICITY.get(row.scope, 0), row.overlay_rev),
    )
    merged: dict[str, object] = {}
    max_rev = 0
    for row in ordered:
        max_rev = max(max_rev, row.overlay_rev)
        if row.kind == OverlayKind.PATCH:
            for key, value in row.patch.items():
                merged[key] = value
    return merged, max_rev


def apply_patch_to_occurrence(
    occurrence: OverlayOccurrenceIn, patch: dict[str, object]
) -> OverlayOccurrenceIn:
    """字段赢。时间字段只在补丁里出现时改这一条的 instance 起止（供 this 使用）。"""
    summary = occurrence.summary
    description = occurrence.description
    location = occurrence.location
    status = occurrence.status
    percent_complete = occurrence.percent_complete
    priority = occurrence.priority
    due_utc = occurrence.due_utc
    is_all_day = occurrence.is_all_day
    instance_start = occurrence.instance_start
    instance_start_local = occurrence.instance_start_local
    instance_end = occurrence.instance_end
    if "summary" in patch and isinstance(patch["summary"], str):
        summary = patch["summary"]
    if "description" in patch:
        description = patch["description"] if isinstance(patch["description"], str) else None
    if "location" in patch:
        location = patch["location"] if isinstance(patch["location"], str) else None
    if "status" in patch:
        status = patch["status"] if isinstance(patch["status"], str) else None
    if "percent_complete" in patch:
        raw = patch["percent_complete"]
        percent_complete = int(raw) if isinstance(raw, int) else percent_complete
    if "priority" in patch:
        raw = patch["priority"]
        priority = int(raw) if isinstance(raw, int) else priority
    if "due" in patch:
        due_utc = _as_datetime(patch["due"]) or due_utc
    if "dtstart" in patch:
        parsed = _as_datetime(patch["dtstart"])
        if parsed is not None:
            instance_start = parsed
            instance_start_local = parsed.replace(tzinfo=None)
    if "dtend" in patch:
        parsed = _as_datetime(patch["dtend"])
        if parsed is not None:
            instance_end = parsed
    if "time_type" in patch and isinstance(patch["time_type"], str):
        is_all_day = patch["time_type"] == "date"
    return OverlayOccurrenceIn(
        collection_id=occurrence.collection_id,
        uid=occurrence.uid,
        resource_id=occurrence.resource_id,
        recurrence_id=occurrence.recurrence_id,
        instance_start=instance_start,
        instance_end=instance_end,
        summary=summary,
        description=description,
        location=location,
        status=status,
        percent_complete=percent_complete,
        priority=priority,
        due_utc=due_utc,
        etag=occurrence.etag,
        component_type=occurrence.component_type,
        instance_start_local=instance_start_local,
        is_all_day=is_all_day,
    )


def apply_occurrences(
    occurrences: list[OverlayOccurrenceIn],
    rows: list[OverlayRow],
    *,
    start: datetime,
    end: datetime,
) -> list[OverlayOccurrenceOut]:
    """叠补丁与隐藏；add 行在窗口内追加。隐藏实例留在列表。"""
    out: list[OverlayOccurrenceOut] = []
    for occurrence in occurrences:
        matching = [row for row in rows if row_matches(occurrence, row)]
        patches = [row for row in matching if row.kind == OverlayKind.PATCH]
        hides = [row for row in matching if row.kind == OverlayKind.HIDE]
        merged, patch_rev = merge_patches(patches)
        hide_rev = max((row.overlay_rev for row in hides), default=0)
        max_rev = max(patch_rev, hide_rev)
        applied = apply_patch_to_occurrence(occurrence, merged) if merged else occurrence
        state: OverlayState = "none"
        if hides:
            state = "hide"
        elif merged:
            state = "patch"
        out.append(
            _to_out(
                applied,
                overlay=state,
                overlay_rev=max_rev,
                patch=merged,
            )
        )
    for row in rows:
        if row.kind != OverlayKind.ADD:
            continue
        added = _occurrence_from_add(row)
        if added is None:
            continue
        if added.instance_end <= start or added.instance_start >= end:
            continue
        hide_rows = [
            item
            for item in rows
            if item.kind == OverlayKind.HIDE
            and item.collection_id == row.collection_id
            and item.uid == row.uid
            and row_matches(added, item)
        ]
        patch_rows = [
            item
            for item in rows
            if item.kind == OverlayKind.PATCH
            and item.collection_id == row.collection_id
            and item.uid == row.uid
            and row_matches(added, item)
        ]
        merged, patch_rev = merge_patches(patch_rows)
        applied = apply_patch_to_occurrence(added, merged) if merged else added
        add_state: OverlayState = "hide" if hide_rows else "add"
        max_rev = max(
            row.overlay_rev,
            patch_rev,
            max((item.overlay_rev for item in hide_rows), default=0),
        )
        out.append(
            _to_out(
                applied,
                overlay=add_state,
                overlay_rev=max_rev,
                patch={**row.patch, **merged},
            )
        )
    out.sort(key=lambda item: (item.instance_start, item.uid))
    return out


def apply_component_rows(
    component: CalComponent,
    rows: list[OverlayRow],
    collection_id: int,
    uid: str,
    *,
    recurrence_id: str | None = None,
    instance_start: datetime | None = None,
) -> CalComponent:
    """对原始组件应用选中实例的字段覆盖。"""
    probe_start = instance_start or datetime(1970, 1, 1, tzinfo=UTC)
    probe = OverlayOccurrenceIn(
        collection_id=collection_id,
        uid=uid,
        resource_id=None,
        recurrence_id=recurrence_id,
        instance_start=probe_start,
        instance_end=probe_start,
    )
    matching = [row for row in rows if row.kind == OverlayKind.PATCH and row_matches(probe, row)]
    merged, _rev = merge_patches(matching)
    return apply_component(component, merged) if merged else component


def apply_component(component: CalComponent, patch: dict[str, object]) -> CalComponent:
    """字段级叠到组件上；返回拷贝，不改入参。"""
    cloned = copy.deepcopy(component)
    apply_partial(cloned, _patch_to_partial(patch))
    return cloned


def _to_out(
    occurrence: OverlayOccurrenceIn,
    *,
    overlay: OverlayState,
    overlay_rev: int,
    patch: dict[str, object],
) -> OverlayOccurrenceOut:
    return OverlayOccurrenceOut(
        collection_id=occurrence.collection_id,
        uid=occurrence.uid,
        resource_id=occurrence.resource_id,
        recurrence_id=occurrence.recurrence_id,
        instance_start=occurrence.instance_start,
        instance_end=occurrence.instance_end,
        summary=occurrence.summary,
        description=occurrence.description,
        location=occurrence.location,
        status=occurrence.status,
        percent_complete=occurrence.percent_complete,
        priority=occurrence.priority,
        due_utc=occurrence.due_utc,
        etag=occurrence.etag,
        component_type=occurrence.component_type,
        overlay=overlay,
        overlay_rev=overlay_rev,
        view_etag=view_etag(occurrence.etag, overlay_rev),
        patch=patch,
        instance_start_local=occurrence.instance_start_local,
        is_all_day=occurrence.is_all_day,
    )


def _occurrence_from_add(row: OverlayRow) -> OverlayOccurrenceIn | None:
    start = _as_datetime(row.patch.get("dtstart")) or _as_datetime(row.patch.get("due"))
    if start is None:
        return None
    end = _as_datetime(row.patch.get("dtend")) or start
    component_type = row.patch.get("component_type")
    kind = component_type if isinstance(component_type, str) else "VEVENT"
    summary = row.patch.get("summary")
    description = row.patch.get("description")
    location = row.patch.get("location")
    status = row.patch.get("status")
    return OverlayOccurrenceIn(
        collection_id=row.collection_id,
        uid=row.uid,
        resource_id=row.resource_id,
        recurrence_id=row.recurrence_id,
        instance_start=start,
        instance_end=end,
        summary=summary if isinstance(summary, str) else None,
        description=description if isinstance(description, str) else None,
        location=location if isinstance(location, str) else None,
        status=status if isinstance(status, str) else None,
        percent_complete=_as_int(row.patch.get("percent_complete")),
        priority=_as_int(row.patch.get("priority")),
        due_utc=_as_datetime(row.patch.get("due")),
        etag=None,
        component_type=kind,
        instance_start_local=start.replace(tzinfo=None),
        is_all_day=row.patch.get("time_type") == "date",
    )


def _patch_to_partial(patch: dict[str, object]) -> PartialFields:
    kwargs: dict[str, Any] = {}
    for name in _TEXT_FIELDS:
        if name in patch:
            value = patch[name]
            kwargs[name] = value if isinstance(value, str) else None
    if "classification" in patch:
        value = patch["classification"]
        kwargs["classification"] = value if isinstance(value, str) else None
    if "percent_complete" in patch:
        kwargs["percent_complete"] = _as_int(patch["percent_complete"])
    if "priority" in patch:
        kwargs["priority"] = _as_int(patch["priority"])
    if "dtstart" in patch:
        kwargs["dtstart"] = _as_datetime(patch["dtstart"]) or UNSET
    if "dtend" in patch:
        kwargs["dtend"] = _as_datetime(patch["dtend"]) or UNSET
    if "due" in patch:
        kwargs["due"] = _as_datetime(patch["due"]) or UNSET
    if "tzid" in patch:
        value = patch["tzid"]
        kwargs["tzid"] = value if isinstance(value, str) else None
    if "time_type" in patch:
        value = patch["time_type"]
        if isinstance(value, str):
            kwargs["time_type"] = value
    if "rrule" in patch:
        value = patch["rrule"]
        kwargs["rrule"] = value if isinstance(value, str) else None
    if "categories" in patch and isinstance(patch["categories"], list):
        kwargs["categories"] = [str(item) for item in patch["categories"]]
    if "completed" in patch:
        kwargs["completed"] = _as_datetime(patch["completed"])
    return PartialFields(**kwargs)


def _as_datetime(value: object) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if not isinstance(value, str) or not value:
        return None
    text = value.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _as_int(value: object) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    return None
