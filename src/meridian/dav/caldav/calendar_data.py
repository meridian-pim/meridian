"""calendar-data 展开、部分检索与 recurrence-set 裁剪。"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from lxml import etree

from meridian.core.errors import InvalidPayloadError
from meridian.dav.caldav.query import TimeRange, parse_ical_utc
from meridian.dav.webdav.xml import NS_CALDAV, localname, namespace
from meridian.formats.ical.parse import ParsedCalendarObject
from meridian.formats.ical.parse import parse as parse_ical
from meridian.formats.ical.recurrence import Occurrence, expand
from meridian.formats.ical.serialize import serialize
from meridian.formats.ical.structure import CalComponent, CalProp
from meridian.formats.ical.timemodel import (
    TimeType,
    classify_prop,
    format_time_value,
    parse_duration,
    vtimezone_map,
)

_SKIP_ON_EXPAND = frozenset(
    {"RRULE", "RDATE", "EXDATE", "DURATION", "DTSTART", "DTEND", "RECURRENCE-ID"}
)


@dataclass(frozen=True, slots=True)
class CompSelect:
    name: str
    props: frozenset[str] | None
    comps: tuple[CompSelect, ...] | None


@dataclass(frozen=True, slots=True)
class CalendarDataSpec:
    expand: TimeRange | None = None
    limit_recurrence: TimeRange | None = None
    limit_freebusy: TimeRange | None = None
    select: CompSelect | None = None

    @property
    def identity(self) -> bool:
        return (
            self.expand is None
            and self.limit_recurrence is None
            and self.limit_freebusy is None
            and self.select is None
        )


def parse_calendar_data_element(el: etree._Element | None) -> CalendarDataSpec:
    if el is None:
        return CalendarDataSpec()
    expand_range: TimeRange | None = None
    limit_recurrence: TimeRange | None = None
    limit_freebusy: TimeRange | None = None
    select: CompSelect | None = None
    for child in _elements(el):
        if namespace(child) != NS_CALDAV:
            continue
        loc = localname(child)
        if loc == "expand":
            expand_range = _required_range(child, "expand")
        elif loc == "limit-recurrence-set":
            limit_recurrence = _required_range(child, "limit-recurrence-set")
        elif loc == "limit-freebusy-set":
            limit_freebusy = _required_range(child, "limit-freebusy-set")
        elif loc == "comp":
            select = parse_comp_select(child)
    return CalendarDataSpec(
        expand=expand_range,
        limit_recurrence=limit_recurrence,
        limit_freebusy=limit_freebusy,
        select=select,
    )


def parse_comp_select(el: etree._Element) -> CompSelect:
    name = (el.get("name") or "").upper()
    if not name:
        raise InvalidPayloadError("calendar-data comp 缺少 name")
    prop_names: list[str] = []
    comps: list[CompSelect] = []
    for child in _elements(el):
        if namespace(child) != NS_CALDAV:
            continue
        loc = localname(child)
        if loc == "prop":
            prop_name = (child.get("name") or "").upper()
            if prop_name:
                prop_names.append(prop_name)
        elif loc == "comp":
            comps.append(parse_comp_select(child))
    return CompSelect(
        name=name,
        props=frozenset(prop_names) if prop_names else None,
        comps=tuple(comps) if comps else None,
    )


def render_calendar_data(
    raw: str,
    spec: CalendarDataSpec,
    *,
    default_tzid: str,
    max_instances: int,
    overlay_rows: Sequence[Any] | None = None,
    collection_id: int | None = None,
) -> str:
    if spec.identity:
        return raw
    parsed = parse_ical(raw, default_tzid=default_tzid)
    tree = parsed.tree
    if spec.expand is not None:
        tree = _expand_tree(parsed, spec.expand, default_tzid, max_instances)
        # Overlay hide in CalDAV expand: omit matching instances from the
        # synthetic expanded calendar-data. Never written to raw_data (ADR 0014).
        if overlay_rows and collection_id is not None:
            from meridian.domain.overlay.synthesize import apply_expand_overlay

            tree = apply_expand_overlay(
                tree,
                list(overlay_rows),
                collection_id=collection_id,
                default_tzid=default_tzid,
            )
    elif spec.limit_recurrence is not None:
        tree = _limit_recurrence_tree(parsed, spec.limit_recurrence, default_tzid)
    if spec.limit_freebusy is not None:
        tree = _limit_freebusy_tree(tree, spec.limit_freebusy)
    if spec.select is not None:
        tree = apply_select(tree, spec.select)
    return serialize(tree).decode("utf-8")


def apply_select(component: CalComponent, select: CompSelect) -> CalComponent:
    if component.name != select.name:
        return CalComponent(name=component.name)
    props = _selected_props(component, select)
    if select.comps is None:
        return CalComponent(name=component.name, props=props, components=list(component.components))
    by_name = {item.name: item for item in select.comps}
    children = [
        apply_select(child, by_name[child.name])
        for child in component.components
        if child.name in by_name
    ]
    return CalComponent(name=component.name, props=props, components=children)


def _selected_props(component: CalComponent, select: CompSelect) -> list[CalProp]:
    if select.props is None:
        return list(component.props)
    want = set(select.props)
    want.add("UID")
    return [prop for prop in component.props if prop.name in want]


def _expand_tree(
    parsed: ParsedCalendarObject,
    tr: TimeRange,
    default_tzid: str,
    max_instances: int,
) -> CalComponent:
    root = CalComponent(name="VCALENDAR", props=list(parsed.tree.props), components=[])
    for child in parsed.tree.components:
        if child.name == "VTIMEZONE":
            root.components.append(child)
    occs = expand(
        parsed,
        window_start=tr.start or parsed.span.start.utc,
        window_end=tr.end or parsed.span.end.utc,
        default_tzid=default_tzid,
        max_instances=max_instances,
    )
    for occ in occs:
        inst = _instance_from_master(parsed.master, occ)
        if occ.is_cancelled:
            inst.replace("STATUS", "CANCELLED")
        root.components.append(inst)
    return root


def _instance_from_master(master: CalComponent, occ: Occurrence) -> CalComponent:
    inst = CalComponent(name=master.name, props=[], components=list(master.components))
    for prop in master.props:
        if prop.name in _SKIP_ON_EXPAND:
            continue
        inst.props.append(prop)
    start_val, start_params = format_time_value(occ.start)
    end_val, end_params = format_time_value(occ.end)
    inst.props.append(CalProp("DTSTART", start_params, start_val))
    inst.props.append(CalProp("DTEND", end_params, end_val))
    if occ.recurrence_id:
        inst.props.append(_recurrence_id_prop(occ))
    return inst


def _recurrence_id_prop(occ: Occurrence) -> CalProp:
    rid = occ.recurrence_id or ""
    if len(rid) == 8 and "T" not in rid:
        params: tuple[tuple[str, str], ...] = (("VALUE", "DATE"),)
    elif rid.endswith("Z"):
        params = ()
    elif occ.start.time_type is TimeType.ZONED and occ.start.tzid:
        params = (("TZID", occ.start.tzid),)
    else:
        params = ()
    return CalProp("RECURRENCE-ID", params, rid)


def _limit_recurrence_tree(
    parsed: ParsedCalendarObject, tr: TimeRange, default_tzid: str
) -> CalComponent:
    tz_map = vtimezone_map(parsed.tree)
    start = tr.start or parsed.span.start.utc
    end = tr.end or parsed.span.end.utc
    root = CalComponent(name="VCALENDAR", props=list(parsed.tree.props), components=[])
    for child in parsed.tree.components:
        if child.name == "VTIMEZONE":
            root.components.append(child)
            continue
        if child.get("RECURRENCE-ID") is None:
            root.components.append(child)
            continue
        if _override_in_range(child, start, end, default_tzid, tz_map):
            root.components.append(child)
    return root


def _override_in_range(
    component: CalComponent,
    start: datetime,
    end: datetime,
    default_tzid: str,
    tz_map: dict[str, CalComponent],
) -> bool:
    for name in ("RECURRENCE-ID", "DTSTART"):
        prop = component.get(name)
        if prop is None:
            continue
        try:
            point = classify_prop(prop, default_tzid=default_tzid, tz_map=tz_map)
        except InvalidPayloadError:
            continue
        if start <= point.utc < end:
            return True
    return False


def _limit_freebusy_tree(tree: CalComponent, tr: TimeRange) -> CalComponent:
    start = tr.start
    end = tr.end
    if start is None or end is None:
        return tree
    children: list[CalComponent] = []
    for child in tree.components:
        if child.name != "VFREEBUSY":
            children.append(child)
            continue
        clipped = CalComponent(name="VFREEBUSY", props=[], components=list(child.components))
        for prop in child.props:
            if prop.name != "FREEBUSY":
                clipped.props.append(prop)
                continue
            kept = _clip_freebusy_value(prop.value, start, end)
            if kept:
                clipped.props.append(CalProp(prop.name, prop.params, kept))
        children.append(clipped)
    return CalComponent(name=tree.name, props=list(tree.props), components=children)


def _clip_freebusy_value(value: str, range_start: datetime, range_end: datetime) -> str:
    kept: list[str] = []
    for piece in value.split(","):
        piece = piece.strip()
        if not piece:
            continue
        start_raw, sep, rest = piece.partition("/")
        try:
            period_start = parse_ical_utc(start_raw)
        except InvalidPayloadError:
            kept.append(piece)
            continue
        if not sep:
            period_end = period_start
        elif rest.upper().startswith("P") or rest.upper().startswith("-P"):
            period_end = period_start + parse_duration(rest)
        else:
            try:
                period_end = parse_ical_utc(rest)
            except InvalidPayloadError:
                kept.append(piece)
                continue
        if period_start < range_end and period_end > range_start:
            kept.append(piece)
    return ",".join(kept)


def _required_range(el: etree._Element, label: str) -> TimeRange:
    start_raw = el.get("start")
    end_raw = el.get("end")
    if not start_raw or not end_raw:
        raise InvalidPayloadError(f"{label} 需要 start 与 end")
    return TimeRange(start=parse_ical_utc(start_raw), end=parse_ical_utc(end_raw))


def _elements(parent: etree._Element) -> list[etree._Element]:
    return [child for child in parent if isinstance(child.tag, str)]
