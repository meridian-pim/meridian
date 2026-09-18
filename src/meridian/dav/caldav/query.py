"""CalDAV calendar-query 过滤器（RFC 4791 §7.8 / §9.7 / §9.9）。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from lxml import etree

from meridian.core.errors import InvalidPayloadError
from meridian.dav.webdav.xml import NS_CALDAV, localname, namespace
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.events.service import EventService
from meridian.domain.resources.repository import ResourceRepository
from meridian.formats.ical.parse import ParsedCalendarObject
from meridian.formats.ical.parse import parse as parse_ical
from meridian.formats.ical.recurrence import expand
from meridian.formats.ical.structure import CalComponent, CalProp, unescape_text
from meridian.formats.ical.timemodel import (
    TimePoint,
    classify_prop,
    derive_end,
    parse_duration,
    shift,
    vtimezone_map,
)

_MAIN_COMPS = frozenset({"VEVENT", "VTODO", "VJOURNAL"})
_UNBOUNDED_START = datetime(1, 1, 1, tzinfo=UTC)
_UNBOUNDED_END = datetime(9999, 12, 31, 23, 59, 59, tzinfo=UTC)


@dataclass(frozen=True, slots=True)
class TimeRange:
    start: datetime | None
    end: datetime | None


@dataclass(frozen=True, slots=True)
class TextMatch:
    text: str
    collation: str
    negate: bool


@dataclass(frozen=True, slots=True)
class ParamFilter:
    name: str
    is_not_defined: bool
    text_match: TextMatch | None


@dataclass(frozen=True, slots=True)
class PropFilter:
    name: str
    is_not_defined: bool
    time_range: TimeRange | None
    text_match: TextMatch | None
    param_filters: tuple[ParamFilter, ...]


@dataclass(frozen=True, slots=True)
class CompFilter:
    name: str
    is_not_defined: bool
    time_range: TimeRange | None
    prop_filters: tuple[PropFilter, ...]
    comp_filters: tuple[CompFilter, ...]


@dataclass(frozen=True, slots=True)
class FilterContext:
    parsed: ParsedCalendarObject
    default_tzid: str
    max_instances: int
    tz_map: dict[str, CalComponent]
    parent: CalComponent | None = None


def parse_ical_utc(value: str) -> datetime:
    text = value.strip()
    try:
        if text.endswith("Z"):
            return datetime.strptime(text, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
        if "T" in text:
            return datetime.strptime(text, "%Y%m%dT%H%M%S").replace(tzinfo=UTC)
        return datetime.strptime(text, "%Y%m%d").replace(tzinfo=UTC)
    except ValueError as exc:
        raise InvalidPayloadError("无法解析 time-range", value=value) from exc


def parse_filter(root: etree._Element) -> list[CompFilter]:
    """从 calendar-query 根取出 C:filter 下的 comp-filter。"""
    filter_el = None
    for child in _elements(root):
        if namespace(child) == NS_CALDAV and localname(child) == "filter":
            filter_el = child
            break
    if filter_el is None:
        raise InvalidPayloadError("calendar-query 缺少 filter")
    filters = [
        parse_comp_filter(child)
        for child in _elements(filter_el)
        if namespace(child) == NS_CALDAV and localname(child) == "comp-filter"
    ]
    if not filters:
        raise InvalidPayloadError("calendar-query 缺少 comp-filter")
    return filters


def parse_comp_filter(el: etree._Element) -> CompFilter:
    name = (el.get("name") or "").upper()
    if not name:
        raise InvalidPayloadError("comp-filter 缺少 name")
    is_not_defined = False
    time_range: TimeRange | None = None
    prop_filters: list[PropFilter] = []
    comp_filters: list[CompFilter] = []
    for child in _elements(el):
        if namespace(child) != NS_CALDAV:
            continue
        loc = localname(child)
        if loc == "is-not-defined":
            is_not_defined = True
        elif loc == "time-range":
            time_range = parse_time_range(child)
        elif loc == "prop-filter":
            prop_filters.append(parse_prop_filter(child))
        elif loc == "comp-filter":
            comp_filters.append(parse_comp_filter(child))
    return CompFilter(
        name=name,
        is_not_defined=is_not_defined,
        time_range=time_range,
        prop_filters=tuple(prop_filters),
        comp_filters=tuple(comp_filters),
    )


def parse_prop_filter(el: etree._Element) -> PropFilter:
    name = (el.get("name") or "").upper()
    if not name:
        raise InvalidPayloadError("prop-filter 缺少 name")
    is_not_defined = False
    time_range: TimeRange | None = None
    text_match: TextMatch | None = None
    param_filters: list[ParamFilter] = []
    for child in _elements(el):
        if namespace(child) != NS_CALDAV:
            continue
        loc = localname(child)
        if loc == "is-not-defined":
            is_not_defined = True
        elif loc == "time-range":
            time_range = parse_time_range(child)
        elif loc == "text-match":
            text_match = parse_text_match(child)
        elif loc == "param-filter":
            param_filters.append(parse_param_filter(child))
    return PropFilter(
        name=name,
        is_not_defined=is_not_defined,
        time_range=time_range,
        text_match=text_match,
        param_filters=tuple(param_filters),
    )


def parse_param_filter(el: etree._Element) -> ParamFilter:
    name = (el.get("name") or "").upper()
    if not name:
        raise InvalidPayloadError("param-filter 缺少 name")
    is_not_defined = False
    text_match: TextMatch | None = None
    for child in _elements(el):
        if namespace(child) != NS_CALDAV:
            continue
        loc = localname(child)
        if loc == "is-not-defined":
            is_not_defined = True
        elif loc == "text-match":
            text_match = parse_text_match(child)
    return ParamFilter(name=name, is_not_defined=is_not_defined, text_match=text_match)


def parse_text_match(el: etree._Element) -> TextMatch:
    collation = (el.get("collation") or "i;unicode-casemap").strip() or "i;unicode-casemap"
    negate = (el.get("negate-condition") or "no").strip().lower() == "yes"
    return TextMatch(text=el.text or "", collation=collation, negate=negate)


def parse_time_range(el: etree._Element) -> TimeRange:
    start_raw = el.get("start")
    end_raw = el.get("end")
    start = parse_ical_utc(start_raw) if start_raw else None
    end = parse_ical_utc(end_raw) if end_raw else None
    return TimeRange(start=start, end=end)


async def find_matching_resources(
    session: Any,
    collection_id: int,
    filters: list[CompFilter],
    *,
    runtime: RuntimeSettings,
    default_tzid: str,
    user_id: int | None = None,
    apply_overlay: bool = False,
    members: list[Any] | None = None,
) -> list[Any]:
    live = (
        members
        if members is not None
        else await ResourceRepository().list_live(session, collection_id)
    )
    types = _positive_main_types(filters)
    candidates = [row for row in live if not types or row.component_type in types]
    vevent_range = _vevent_time_range(filters)
    if vevent_range is not None and types == {"VEVENT"}:
        if apply_overlay and user_id is not None:
            view_occs = await EventService(runtime).list_occurrence_views(
                session,
                user_id,
                [collection_id],
                vevent_range.start or _UNBOUNDED_START,
                vevent_range.end or _UNBOUNDED_END,
                component_type="VEVENT",
                default_tzid=default_tzid,
                include_cancelled=True,
                apply_overlay=True,
            )
            dav_ids = {int(occ.resource_id) for occ in view_occs if occ.resource_id}
            add_uids = {occ.uid for occ in view_occs if not occ.resource_id}
            candidates = [
                row
                for row in candidates
                if int(getattr(row, "id", 0) or 0) in dav_ids
                or str(getattr(row, "uid", "") or "") in add_uids
            ]
        else:
            raw_occs = await EventService(runtime).list_occurrences(
                session,
                [collection_id],
                vevent_range.start or _UNBOUNDED_START,
                vevent_range.end or _UNBOUNDED_END,
                component_type="VEVENT",
                default_tzid=default_tzid,
                include_cancelled=True,
            )
            ids = {occ.resource_id for occ in raw_occs}
            candidates = [row for row in candidates if row.id in ids]
    matched: list[Any] = []
    max_instances = runtime.occurrence.max_per_resource
    for resource in candidates:
        try:
            parsed = parse_ical(resource.raw_data, default_tzid=default_tzid)
        except InvalidPayloadError:
            continue
        ctx = FilterContext(
            parsed=parsed,
            default_tzid=default_tzid,
            max_instances=max_instances,
            tz_map=vtimezone_map(parsed.tree),
        )
        if resource_matches(parsed, filters, ctx):
            matched.append(resource)
    return matched


def resource_matches(
    parsed: ParsedCalendarObject, filters: list[CompFilter], ctx: FilterContext
) -> bool:
    return all(match_comp_filter([parsed.tree], item, ctx) for item in filters)


def match_comp_filter(scope: list[CalComponent], filt: CompFilter, ctx: FilterContext) -> bool:
    named = [comp for comp in scope if comp.name == filt.name]
    if filt.is_not_defined:
        return not named
    if not named:
        return False
    return any(_match_comp_details(comp, filt, ctx) for comp in named)


def _match_comp_details(component: CalComponent, filt: CompFilter, ctx: FilterContext) -> bool:
    if filt.time_range is not None and not _time_range_matches(component, filt.time_range, ctx):
        return False
    for prop_filt in filt.prop_filters:
        if not _match_prop_filter(component, prop_filt, ctx):
            return False
    nested_ctx = FilterContext(
        parsed=ctx.parsed,
        default_tzid=ctx.default_tzid,
        max_instances=ctx.max_instances,
        tz_map=ctx.tz_map,
        parent=component,
    )
    return all(
        match_comp_filter(component.components, child, nested_ctx) for child in filt.comp_filters
    )


def _match_prop_filter(component: CalComponent, filt: PropFilter, ctx: FilterContext) -> bool:
    props = component.get_all(filt.name)
    if filt.is_not_defined:
        return not props
    if not props:
        return False
    return any(_match_one_prop(prop, filt, ctx) for prop in props)


def _match_one_prop(prop: CalProp, filt: PropFilter, ctx: FilterContext) -> bool:
    if filt.time_range is not None:
        try:
            point = classify_prop(prop, default_tzid=ctx.default_tzid, tz_map=ctx.tz_map)
        except InvalidPayloadError:
            return False
        if not _point_in_range(point.utc, filt.time_range):
            return False
    if filt.text_match is not None and not _text_matches(
        unescape_text(prop.value), filt.text_match
    ):
        return False
    return all(_match_param(prop, param_filt) for param_filt in filt.param_filters)


def _match_param(prop: CalProp, filt: ParamFilter) -> bool:
    current = prop.param(filt.name)
    if filt.is_not_defined:
        return current is None
    if current is None:
        return False
    if filt.text_match is None:
        return True
    return _text_matches(unescape_text(current), filt.text_match)


def _text_matches(value: str, match: TextMatch) -> bool:
    if match.collation.lower() == "i;octet":
        hit = match.text in value
    else:
        hit = match.text.casefold() in value.casefold()
    return (not hit) if match.negate else hit


def _time_range_matches(component: CalComponent, tr: TimeRange, ctx: FilterContext) -> bool:
    try:
        if component.name == "VEVENT":
            return _vevent_overlaps(ctx, tr)
        if component.name == "VTODO":
            return _vtodo_overlaps(component, tr, ctx)
        if component.name == "VALARM":
            return _valarm_overlaps(component, tr, ctx)
        return _generic_interval_overlaps(component, tr, ctx)
    except InvalidPayloadError:
        return False


def _vevent_overlaps(ctx: FilterContext, tr: TimeRange) -> bool:
    occs = expand(
        ctx.parsed,
        window_start=tr.start or _UNBOUNDED_START,
        window_end=tr.end or _UNBOUNDED_END,
        default_tzid=ctx.default_tzid,
        max_instances=ctx.max_instances,
    )
    return bool(occs)


def _vtodo_overlaps(component: CalComponent, tr: TimeRange, ctx: FilterContext) -> bool:
    dtstart = component.get("DTSTART")
    due = component.get("DUE")
    duration = component.get("DURATION")
    completed = component.get("COMPLETED")
    created = component.get("CREATED")
    if dtstart is None and due is None and completed is None and created is None:
        return True
    if dtstart is not None and (due is not None or duration is not None):
        start = classify_prop(dtstart, default_tzid=ctx.default_tzid, tz_map=ctx.tz_map)
        end = derive_end(
            start,
            dtend=due,
            duration=duration,
            default_tzid=ctx.default_tzid,
            tz_map=ctx.tz_map,
        )
        if _interval_overlaps(start.utc, end.utc, tr):
            return True
    elif dtstart is not None:
        start = classify_prop(dtstart, default_tzid=ctx.default_tzid, tz_map=ctx.tz_map)
        if _point_in_range(start.utc, tr):
            return True
    elif due is not None:
        point = classify_prop(due, default_tzid=ctx.default_tzid, tz_map=ctx.tz_map)
        if _point_in_range(point.utc, tr):
            return True
    if completed is not None:
        point = classify_prop(completed, default_tzid=ctx.default_tzid, tz_map=ctx.tz_map)
        if _point_in_range(point.utc, tr):
            return True
    if created is not None:
        point = classify_prop(created, default_tzid=ctx.default_tzid, tz_map=ctx.tz_map)
        if _point_in_range(point.utc, tr):
            return True
    return False


def _valarm_overlaps(alarm: CalComponent, tr: TimeRange, ctx: FilterContext) -> bool:
    parent = ctx.parent
    if parent is not None and parent.name == "VEVENT" and ctx.parsed.is_recurring:
        pad = timedelta(days=366)
        window_start = (tr.start - pad) if tr.start is not None else _UNBOUNDED_START
        window_end = (tr.end + pad) if tr.end is not None else _UNBOUNDED_END
        for occ in expand(
            ctx.parsed,
            window_start=window_start,
            window_end=window_end,
            default_tzid=ctx.default_tzid,
            max_instances=ctx.max_instances,
        ):
            if occ.is_cancelled:
                continue
            instant = _trigger_utc(alarm, occ.start, occ.end, ctx)
            if instant is not None and _point_in_range(instant, tr):
                return True
        return False
    span = _component_span(parent, ctx) if parent is not None else None
    if span is None:
        span = (ctx.parsed.span.start, ctx.parsed.span.end)
    instant = _trigger_utc(alarm, span[0], span[1], ctx)
    return instant is not None and _point_in_range(instant, tr)


def _generic_interval_overlaps(component: CalComponent, tr: TimeRange, ctx: FilterContext) -> bool:
    span = _component_span(component, ctx)
    if span is None:
        return False
    return _interval_overlaps(span[0].utc, span[1].utc, tr)


def _component_span(
    component: CalComponent, ctx: FilterContext
) -> tuple[TimePoint, TimePoint] | None:
    start_prop = component.get("DTSTART")
    if start_prop is None:
        due = component.get("DUE")
        if due is None:
            return None
        point = classify_prop(due, default_tzid=ctx.default_tzid, tz_map=ctx.tz_map)
        return point, point
    start = classify_prop(start_prop, default_tzid=ctx.default_tzid, tz_map=ctx.tz_map)
    end = derive_end(
        start,
        dtend=component.get("DTEND"),
        duration=component.get("DURATION"),
        default_tzid=ctx.default_tzid,
        tz_map=ctx.tz_map,
    )
    return start, end


def _trigger_utc(
    alarm: CalComponent, start: TimePoint, end: TimePoint, ctx: FilterContext
) -> datetime | None:
    trigger = alarm.get("TRIGGER")
    if trigger is None:
        return None
    value_type = (trigger.param("VALUE") or "").upper()
    related = (trigger.param("RELATED") or "START").upper()
    if value_type == "DATE-TIME" or (
        trigger.value and "T" in trigger.value and not trigger.value.upper().startswith(("P", "-P"))
    ):
        try:
            return classify_prop(trigger, default_tzid=ctx.default_tzid, tz_map=ctx.tz_map).utc
        except InvalidPayloadError:
            return None
    try:
        delta = parse_duration(trigger.value)
    except InvalidPayloadError:
        try:
            return classify_prop(trigger, default_tzid=ctx.default_tzid, tz_map=ctx.tz_map).utc
        except InvalidPayloadError:
            return None
    base = end if related == "END" else start
    return shift(base, delta, default_tzid=ctx.default_tzid).utc


def _point_in_range(instant: datetime, tr: TimeRange) -> bool:
    start = tr.start or _UNBOUNDED_START
    end = tr.end or _UNBOUNDED_END
    return start <= instant < end


def _interval_overlaps(start: datetime, end: datetime, tr: TimeRange) -> bool:
    range_start = tr.start or _UNBOUNDED_START
    range_end = tr.end or _UNBOUNDED_END
    if end <= start:
        return range_start <= start < range_end
    return start < range_end and end > range_start


def _positive_main_types(filters: list[CompFilter]) -> set[str]:
    found: set[str] = set()
    for item in filters:
        _collect_main_types(item, found)
    return found


def _collect_main_types(filt: CompFilter, found: set[str]) -> None:
    if filt.name in _MAIN_COMPS and not filt.is_not_defined:
        found.add(filt.name)
    for child in filt.comp_filters:
        _collect_main_types(child, found)


def _vevent_time_range(filters: list[CompFilter]) -> TimeRange | None:
    for item in filters:
        found = _find_vevent_time_range(item)
        if found is not None:
            return found
    return None


def _find_vevent_time_range(filt: CompFilter) -> TimeRange | None:
    if filt.name == "VEVENT" and filt.time_range is not None and not filt.is_not_defined:
        return filt.time_range
    for child in filt.comp_filters:
        found = _find_vevent_time_range(child)
        if found is not None:
            return found
    return None


def _elements(parent: etree._Element) -> list[etree._Element]:
    return [child for child in parent if isinstance(child.tag, str)]
