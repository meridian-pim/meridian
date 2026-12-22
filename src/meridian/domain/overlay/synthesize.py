"""覆盖层 ICS 合成与 DAV PUT 意图。不写 raw_data。不使用 formats/ical/merge.py。"""

from __future__ import annotations

import copy
import hashlib
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime

from meridian.core.clock import get_clock
from meridian.core.errors import InvalidPayloadError
from meridian.core.ids import is_valid_href
from meridian.db.types import OverlayKind
from meridian.domain.events.schemas import RecurrenceScope
from meridian.domain.overlay.apply import apply_component, merge_patches, row_matches
from meridian.domain.overlay.patch import (
    event_fields_from_patch,
    event_fields_to_overlay_patch,
    task_fields_from_patch,
    task_fields_to_overlay_patch,
)
from meridian.domain.overlay.schemas import OverlayOccurrenceIn, OverlayRow
from meridian.formats.ical.from_fields import (
    EventFields,
    TaskFields,
    from_event_fields,
    from_task_fields,
)
from meridian.formats.ical.parse import ParsedCalendarObject, parse
from meridian.formats.ical.recurrence import format_recurrence_id
from meridian.formats.ical.serialize import serialize
from meridian.formats.ical.structure import CalComponent
from meridian.formats.ical.timemodel import TimePoint, TimeType, classify_prop, vtimezone_map

_HREF_UID = re.compile(r"^[A-Za-z0-9._-]+$")
_MAIN = frozenset({"VEVENT", "VTODO", "VJOURNAL"})


def overlay_add_href(uid: str) -> str:
    """稳定的 overlay-add 文件名，必须通过 ``is_valid_href``。"""
    if _HREF_UID.fullmatch(uid):
        href = f"overlay-{uid}.ics"
        if is_valid_href(href):
            return href
    digest = hashlib.sha256(uid.encode("utf-8")).hexdigest()[:32]
    return f"overlay-{digest}.ics"


def synthesize_calendar(
    raw: str, collection_id: int, rows: list[OverlayRow], default_tzid: str
) -> str:
    """合成 DAV 正文，使用调用方已读取的覆盖行。"""
    if not any(row.kind == OverlayKind.PATCH for row in rows):
        return raw
    parsed = parse(raw, default_tzid=default_tzid)
    tree = apply_rows_to_calendar(
        parsed.tree, rows, collection_id=collection_id, default_tzid=default_tzid
    )
    return serialize(tree).decode("utf-8")


def synthesize_add_row(row: OverlayRow, rows: list[OverlayRow], default_tzid: str) -> str:
    """以 ADD 行为原文合成覆盖新增项。"""
    dtstamp = row.updated_at or get_clock().now()
    raw = ics_from_add_patch(row.uid, row.patch, dtstamp=dtstamp)
    return synthesize_calendar(raw, row.collection_id, rows, default_tzid)


def apply_rows_to_calendar(
    tree: CalComponent,
    rows: list[OverlayRow],
    *,
    collection_id: int,
    default_tzid: str,
) -> CalComponent:
    """把 PATCH 叠到未展开的 master / override 上。hide 不写 CANCELLED。"""
    patches = [row for row in rows if row.kind == OverlayKind.PATCH]
    if not patches:
        return tree
    cloned = copy.deepcopy(tree)
    tz_map = vtimezone_map(cloned)
    for index, child in enumerate(cloned.components):
        if child.name not in _MAIN:
            continue
        uid = child.text("UID") or ""
        probe = _probe_for_component(
            child, collection_id=collection_id, uid=uid, default_tzid=default_tzid, tz_map=tz_map
        )
        matching = [row for row in patches if row.uid == uid and row_matches(probe, row)]
        merged, _rev = merge_patches(matching)
        if merged:
            cloned.components[index] = apply_component(child, merged)
    return cloned


def apply_expand_overlay(
    tree: CalComponent,
    rows: list[OverlayRow],
    *,
    collection_id: int,
    default_tzid: str,
) -> CalComponent:
    """展开后的实例：字段补丁叠上；匹配 hide 的组件从合成树里省略。

    不得把 CANCELLED / EXDATE 写回 raw_data。CalDAV overlay 视图对 hide
    直接不发给客户端；REST/Web 仍返回 overlay=hide（浅色显示）。
    """
    if not rows:
        return tree
    cloned = copy.deepcopy(tree)
    tz_map = vtimezone_map(cloned)
    kept: list[CalComponent] = []
    for child in cloned.components:
        if child.name not in _MAIN:
            kept.append(child)
            continue
        uid = child.text("UID") or ""
        probe = _probe_for_component(
            child, collection_id=collection_id, uid=uid, default_tzid=default_tzid, tz_map=tz_map
        )
        matching = [row for row in rows if row.uid == uid and row_matches(probe, row)]
        patches = [row for row in matching if row.kind == OverlayKind.PATCH]
        hides = [row for row in matching if row.kind == OverlayKind.HIDE]
        if hides:
            continue
        merged, _rev = merge_patches(patches)
        kept.append(apply_component(child, merged) if merged else child)
    cloned.components = kept
    return cloned


def ics_from_add_patch(uid: str, patch: dict[str, object], *, dtstamp: datetime) -> str:
    component_type = str(patch.get("component_type") or "VEVENT")
    if component_type == "VTODO":
        task_fields = task_fields_from_patch(patch)
        return from_task_fields(task_fields, uid=uid, dtstamp=dtstamp).decode("utf-8")
    event_fields = event_fields_from_patch(patch)
    return from_event_fields(event_fields, uid=uid, dtstamp=dtstamp).decode("utf-8")


def overlay_patch_from_parsed(parsed: ParsedCalendarObject) -> dict[str, object]:
    if parsed.component_type == "VTODO":
        return task_fields_to_overlay_patch(_task_fields_from_parsed(parsed))
    return event_fields_to_overlay_patch(_event_fields_from_parsed(parsed))


@dataclass(frozen=True, slots=True)
class OverlayHide:
    scope: RecurrenceScope
    recurrence_id: str | None


@dataclass(frozen=True, slots=True)
class OverlayPutPlan:
    uid: str
    component_type: str
    is_add: bool
    patch: dict[str, object]
    hides: tuple[OverlayHide, ...]


def plan_overlay_put(
    *,
    original: ParsedCalendarObject | None,
    incoming: ParsedCalendarObject,
    view: ParsedCalendarObject | None = None,
) -> OverlayPutPlan:
    """相对当前视图 diff 字段；相对原文识别 EXDATE / CANCELLED / 删组件为 hide。"""
    if original is None:
        patch = overlay_patch_from_parsed(incoming)
        return OverlayPutPlan(
            uid=incoming.uid,
            component_type=incoming.component_type,
            is_add=True,
            patch=patch,
            hides=(),
        )
    baseline = view or original
    old_fields = overlay_patch_from_parsed(baseline)
    new_fields = overlay_patch_from_parsed(incoming)
    patch = {
        key: value
        for key, value in new_fields.items()
        if key != "component_type" and old_fields.get(key) != value
    }
    hides = _hides_from_put(original, incoming)
    if any(item.scope == "all" for item in hides):
        patch.pop("status", None)
    return OverlayPutPlan(
        uid=incoming.uid,
        component_type=incoming.component_type,
        is_add=False,
        patch=patch,
        hides=hides,
    )


def _hides_from_put(
    original: ParsedCalendarObject, incoming: ParsedCalendarObject
) -> tuple[OverlayHide, ...]:
    found: list[OverlayHide] = []
    seen: set[tuple[str, str | None]] = set()

    def add(scope: RecurrenceScope, recurrence_id: str | None) -> None:
        key = (scope, recurrence_id)
        if key in seen:
            return
        seen.add(key)
        found.append(OverlayHide(scope=scope, recurrence_id=recurrence_id))

    if (incoming.status or "").upper() == "CANCELLED" and (
        original.status or ""
    ).upper() != "CANCELLED":
        add("all", None)
    orig_ex = {_recurrence_id_of_point(point) for point in original.exdates}
    new_ex = {_recurrence_id_of_point(point) for point in incoming.exdates}
    for rid in sorted(new_ex - orig_ex):
        add("this", rid)
    for override in incoming.overrides:
        if (override.text("STATUS") or "").upper() != "CANCELLED":
            continue
        override_rid = override.text("RECURRENCE-ID")
        if override_rid:
            add("this", override_rid)
    orig_rids = {item.text("RECURRENCE-ID") for item in original.overrides}
    new_rids = {item.text("RECURRENCE-ID") for item in incoming.overrides}
    for removed_rid in orig_rids - new_rids:
        if removed_rid:
            add("this", removed_rid)
    return tuple(found)


def _recurrence_id_of_point(point: TimePoint) -> str:
    return format_recurrence_id(point)


def _probe_for_component(
    component: CalComponent,
    *,
    collection_id: int,
    uid: str,
    default_tzid: str,
    tz_map: dict[str, CalComponent],
) -> OverlayOccurrenceIn:
    rid_prop = component.get("RECURRENCE-ID")
    recurrence_id = rid_prop.value if rid_prop is not None else None
    start_prop = component.get("DTSTART") or component.get("DUE") or rid_prop
    instance_start = datetime(1970, 1, 1, tzinfo=UTC)
    if start_prop is not None:
        try:
            instance_start = classify_prop(start_prop, default_tzid=default_tzid, tz_map=tz_map).utc
        except InvalidPayloadError:
            instance_start = datetime(1970, 1, 1, tzinfo=UTC)
    return OverlayOccurrenceIn(
        collection_id=collection_id,
        uid=uid,
        resource_id=None,
        recurrence_id=recurrence_id,
        instance_start=instance_start,
        instance_end=instance_start,
        component_type=component.name,
    )


def _event_fields_from_parsed(parsed: ParsedCalendarObject) -> EventFields:
    start = parsed.span.start
    end = parsed.span.end
    time_type, tzid, dtstart = _temporal_from_point(start)
    dtend: date | datetime | None
    if start.is_all_day:
        dtend = end.as_date
    else:
        _end_type, _end_tz, dtend = _temporal_from_point(end)
    return EventFields(
        summary=parsed.summary or "(无标题)",
        dtstart=dtstart,
        time_type=time_type,
        dtend=dtend,
        tzid=tzid,
        description=parsed.description,
        location=parsed.location,
        status=parsed.status,
        classification=parsed.classification,
        rrule=parsed.rrule,
        categories=list(parsed.categories),
        priority=parsed.priority,
    )


def _task_fields_from_parsed(parsed: ParsedCalendarObject) -> TaskFields:
    start = parsed.span.start
    time_type, tzid, dtstart = _temporal_from_point(start)
    due: date | datetime | None = None
    if parsed.due is not None:
        _due_type, _due_tz, due = _temporal_from_point(parsed.due)
    return TaskFields(
        summary=parsed.summary or "(无标题)",
        time_type=time_type,
        dtstart=dtstart,
        due=due,
        tzid=tzid,
        description=parsed.description,
        location=parsed.location,
        status=parsed.status,
        classification=parsed.classification,
        rrule=parsed.rrule,
        categories=list(parsed.categories),
        percent_complete=parsed.percent_complete,
        completed=parsed.completed_utc,
        priority=parsed.priority,
    )


def _temporal_from_point(point: TimePoint) -> tuple[str, str | None, date | datetime]:
    if point.is_all_day or point.time_type is TimeType.DATE:
        return "date", None, point.as_date
    if point.time_type is TimeType.FLOATING:
        return "floating", None, point.local
    tzid = point.tzid or "UTC"
    return "zoned", tzid, point.utc
