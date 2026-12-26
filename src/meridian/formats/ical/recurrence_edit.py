"""重复事件编辑范围：this / this_and_future / all。

存储不变量：1 DAV 资源 = 1 UID = master + override 同在一份 raw_data。
this_and_future 拆成两条资源，不把系列展开成 N 个 master。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from dateutil.rrule import rrulestr

from meridian.core.errors import InvalidPayloadError
from meridian.formats.ical.from_fields import apply_partial, format_utc_dtstamp, patch_master
from meridian.formats.ical.parse import ParsedCalendarObject, parse
from meridian.formats.ical.recurrence import format_recurrence_id
from meridian.formats.ical.serialize import serialize
from meridian.formats.ical.structure import CalComponent, CalProp, find_main_components
from meridian.formats.ical.timemodel import (
    TimePoint,
    TimeType,
    classify_prop,
    format_time_value,
    shift,
    vtimezone_map,
)

_COUNT_RE = re.compile(r"(?:^|;)COUNT=(\d+)", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class SplitCalendars:
    old_raw: bytes
    new_raw: bytes
    new_uid: str


def update_all(raw: str | bytes, fields: object) -> bytes:
    """只补丁 master；已有 override 保留。"""
    return patch_master(raw, fields)


def update_this(
    raw: str | bytes,
    recurrence_id: str,
    fields: object,
    *,
    dtstamp: datetime | None = None,
    default_tzid: str = "UTC",
) -> bytes:
    """新增或替换带 RECURRENCE-ID 的 override，UID 不变。"""
    parsed = parse(raw, default_tzid=default_tzid)
    tz_map = vtimezone_map(parsed.tree)
    existing = _find_override(parsed.tree, recurrence_id, default_tzid, tz_map)
    if existing is None:
        override = _new_override(parsed.master, recurrence_id, default_tzid, tz_map)
        parsed.tree.components.append(override)
        existing = override
        _remove_matching_exdate(parsed.master, recurrence_id, default_tzid, tz_map)
    apply_partial(existing, fields)
    if dtstamp is not None:
        existing.replace("DTSTAMP", format_utc_dtstamp(dtstamp))
    return serialize(parsed.tree)


def delete_this(
    raw: str | bytes,
    recurrence_id: str,
    *,
    default_tzid: str = "UTC",
) -> bytes:
    """用与 DTSTART 值类型一致的 EXDATE 排除该实例；去掉对应 override。"""
    parsed = parse(raw, default_tzid=default_tzid)
    tz_map = vtimezone_map(parsed.tree)
    override = _find_override(parsed.tree, recurrence_id, default_tzid, tz_map)
    if override is not None:
        parsed.tree.components = [
            child for child in parsed.tree.components if child is not override
        ]
    if not _has_exdate(parsed.master, recurrence_id, default_tzid, tz_map):
        value, params = _rid_parts(parsed.master, recurrence_id)
        parsed.master.props.append(CalProp("EXDATE", params, value))
    return serialize(parsed.tree)


def truncate_this_and_future(
    raw: str | bytes,
    recurrence_id: str,
    *,
    dtstamp: datetime | None = None,
    default_tzid: str = "UTC",
) -> bytes:
    """旧系列在该实例之前结束，不创建新资源。"""
    parsed = parse(raw, default_tzid=default_tzid)
    if not parsed.rrule:
        raise InvalidPayloadError("非重复事件不能 this_and_future")
    tz_map = vtimezone_map(parsed.tree)
    split = _rid_point(parsed.master, recurrence_id, default_tzid, tz_map)
    _truncate_master(parsed, split, default_tzid, tz_map, dtstamp)
    return serialize(parsed.tree)


def split_this_and_future(
    raw: str | bytes,
    recurrence_id: str,
    fields: object,
    *,
    new_uid: str,
    dtstamp: datetime | None = None,
    default_tzid: str = "UTC",
) -> SplitCalendars:
    """把系列拆成旧（UNTIL 在本实例之前）+ 新（本实例起、新 UID）。"""
    parsed = parse(raw, default_tzid=default_tzid)
    if not parsed.rrule:
        raise InvalidPayloadError("非重复事件不能 this_and_future")
    original_rrule = parsed.rrule
    tz_map = vtimezone_map(parsed.tree)
    split = _rid_point(parsed.master, recurrence_id, default_tzid, tz_map)
    snapshot = _copy_component(parsed.tree)
    remaining = _remaining_count(original_rrule, parsed.span.start, split)

    _truncate_master(parsed, split, default_tzid, tz_map, dtstamp)
    old_raw = serialize(parsed.tree)

    snap_master = _master_of(snapshot)
    snap_tz = vtimezone_map(snapshot)
    new_master = _copy_component(snap_master)
    new_master.replace("UID", new_uid)
    start_value, start_params = format_time_value(split)
    new_master.replace("DTSTART", start_value, start_params)
    _shift_dtend(new_master, parsed.span.start, split, default_tzid, snap_tz)
    _set_new_rrule(new_master, original_rrule, remaining)
    _filter_multi_times(
        new_master, "EXDATE", split, keep_before=False, default_tzid=default_tzid, tz_map=snap_tz
    )
    _filter_multi_times(
        new_master, "RDATE", split, keep_before=False, default_tzid=default_tzid, tz_map=snap_tz
    )
    if dtstamp is not None:
        new_master.replace("DTSTAMP", format_utc_dtstamp(dtstamp))
    apply_partial(new_master, fields)

    new_components: list[CalComponent] = []
    for child in snapshot.components:
        if child.name == "VTIMEZONE":
            new_components.append(_copy_component(child))
            continue
        if child is snap_master or (
            child.name == snap_master.name and child.get("RECURRENCE-ID") is None
        ):
            continue
        if _is_override(child) and _point_after(
            _override_point(child, default_tzid, snap_tz), split
        ):
            copied = _copy_component(child)
            copied.replace("UID", new_uid)
            new_components.append(copied)
    new_components.append(new_master)
    new_tree = CalComponent(
        name="VCALENDAR",
        props=[CalProp(prop.name, prop.params, prop.value) for prop in snapshot.props],
        components=new_components,
    )
    return SplitCalendars(old_raw=old_raw, new_raw=serialize(new_tree), new_uid=new_uid)


def _truncate_master(
    parsed: ParsedCalendarObject,
    split: TimePoint,
    default_tzid: str,
    tz_map: dict[str, CalComponent],
    dtstamp: datetime | None,
) -> None:
    master = parsed.master
    tree = parsed.tree
    _apply_until_before(master, split)
    _filter_multi_times(
        master, "EXDATE", split, keep_before=True, default_tzid=default_tzid, tz_map=tz_map
    )
    _filter_multi_times(
        master, "RDATE", split, keep_before=True, default_tzid=default_tzid, tz_map=tz_map
    )
    tree.components = [
        child
        for child in tree.components
        if not _is_override(child)
        or _point_before(_override_point(child, default_tzid, tz_map), split)
    ]
    if dtstamp is not None:
        master.replace("DTSTAMP", format_utc_dtstamp(dtstamp))


def _set_new_rrule(master: CalComponent, original_rrule: str, remaining: int | None) -> None:
    if remaining == 1:
        master.remove_all("RRULE")
        return
    if remaining is not None:
        master.replace("RRULE", _with_count(original_rrule, remaining))
        return
    master.replace("RRULE", _without_count(original_rrule))


def _new_override(
    master: CalComponent,
    recurrence_id: str,
    default_tzid: str,
    tz_map: dict[str, CalComponent],
) -> CalComponent:
    override = _copy_component(master)
    override.remove_all("RRULE")
    override.remove_all("RDATE")
    override.remove_all("EXDATE")
    rid_value, rid_params = _rid_parts(master, recurrence_id)
    _upsert_after(override, "RECURRENCE-ID", rid_value, rid_params, after="UID")
    start_prop = master.get("DTSTART")
    if start_prop is not None:
        override.replace(
            "DTSTART",
            _instance_dtstart_value(start_prop, recurrence_id),
            _dtstart_params(start_prop, recurrence_id),
        )
        start_point = classify_prop(start_prop, default_tzid=default_tzid, tz_map=tz_map)
        rid_point = _rid_point(master, recurrence_id, default_tzid, tz_map)
        _shift_dtend(override, start_point, rid_point, default_tzid, tz_map)
    return override


def _instance_dtstart_value(start_prop: CalProp, recurrence_id: str) -> str:
    if start_prop.param("VALUE") == "DATE" or "T" not in start_prop.value:
        return recurrence_id[:8]
    if "T" in recurrence_id:
        if start_prop.value.endswith("Z") and not recurrence_id.endswith("Z"):
            return f"{recurrence_id}Z"
        return recurrence_id
    time_part = start_prop.value.split("T", 1)[1]
    return f"{recurrence_id[:8]}T{time_part}"


def _dtstart_params(start_prop: CalProp, recurrence_id: str) -> tuple[tuple[str, str], ...]:
    if start_prop.param("VALUE") == "DATE" or "T" not in start_prop.value:
        return (("VALUE", "DATE"),)
    if start_prop.value.endswith("Z") or recurrence_id.endswith("Z"):
        return ()
    tzid = start_prop.param("TZID")
    if tzid:
        return (("TZID", tzid),)
    return ()


def _rid_parts(master: CalComponent, recurrence_id: str) -> tuple[str, tuple[tuple[str, str], ...]]:
    start = master.get("DTSTART")
    if start is None:
        params: tuple[tuple[str, str], ...] = (
            (("VALUE", "DATE"),) if "T" not in recurrence_id else ()
        )
        return recurrence_id, params
    return _instance_dtstart_value(start, recurrence_id), _dtstart_params(start, recurrence_id)


def _find_override(
    tree: CalComponent,
    recurrence_id: str,
    default_tzid: str,
    tz_map: dict[str, CalComponent],
) -> CalComponent | None:
    for component in find_main_components(tree):
        rid = component.get("RECURRENCE-ID")
        if rid is None:
            continue
        point = classify_prop(rid, default_tzid=default_tzid, tz_map=tz_map)
        if format_recurrence_id(point) == recurrence_id:
            return component
    return None


def _master_of(tree: CalComponent) -> CalComponent:
    for component in find_main_components(tree):
        if component.get("RECURRENCE-ID") is None:
            return component
    raise InvalidPayloadError("缺少主组件")


def _rid_point(
    master: CalComponent,
    recurrence_id: str,
    default_tzid: str,
    tz_map: dict[str, CalComponent],
) -> TimePoint:
    start = master.get("DTSTART")
    params = _dtstart_params(start, recurrence_id) if start is not None else ()
    value = _instance_dtstart_value(start, recurrence_id) if start is not None else recurrence_id
    return classify_prop(
        CalProp("DTSTART", params, value), default_tzid=default_tzid, tz_map=tz_map
    )


def _override_point(
    component: CalComponent, default_tzid: str, tz_map: dict[str, CalComponent]
) -> TimePoint:
    rid = component.get("RECURRENCE-ID")
    if rid is None:
        raise InvalidPayloadError("override 缺少 RECURRENCE-ID")
    return classify_prop(rid, default_tzid=default_tzid, tz_map=tz_map)


def _is_override(component: CalComponent) -> bool:
    return (
        component.name in {"VEVENT", "VTODO", "VJOURNAL"}
        and component.get("RECURRENCE-ID") is not None
    )


def _point_before(point: TimePoint, split: TimePoint) -> bool:
    if point.is_all_day and split.is_all_day:
        return point.as_date < split.as_date
    return point.utc < split.utc


def _point_after(point: TimePoint, split: TimePoint) -> bool:
    if point.is_all_day and split.is_all_day:
        return point.as_date > split.as_date
    return point.utc > split.utc


def _apply_until_before(master: CalComponent, split: TimePoint) -> None:
    rrule_prop = master.get("RRULE")
    if rrule_prop is None:
        raise InvalidPayloadError("缺少 RRULE")
    master.replace("RRULE", _with_until(rrule_prop.value, _until_before(split)))


def _until_before(split: TimePoint) -> str:
    if split.is_all_day:
        previous = split.as_date - timedelta(days=1)
        return previous.strftime("%Y%m%d")
    if split.time_type in {TimeType.UTC, TimeType.ZONED}:
        # RFC 5545 要求带时区的 DTSTART 使用 UTC UNTIL，先转换再减秒以跨越 DST。
        return (split.utc - timedelta(seconds=1)).strftime("%Y%m%dT%H%M%SZ")
    return (split.local - timedelta(seconds=1)).strftime("%Y%m%dT%H%M%S")


def _with_until(rrule: str, until: str) -> str:
    parts: list[str] = []
    replaced = False
    for part in rrule.split(";"):
        if not part:
            continue
        key = part.split("=", 1)[0].upper()
        if key == "UNTIL":
            parts.append(f"UNTIL={until}")
            replaced = True
        elif key == "COUNT":
            continue
        else:
            parts.append(part)
    if not replaced:
        parts.append(f"UNTIL={until}")
    return ";".join(parts)


def _with_count(rrule: str, count: int) -> str:
    parts: list[str] = []
    replaced = False
    for part in rrule.split(";"):
        if not part:
            continue
        key = part.split("=", 1)[0].upper()
        if key == "COUNT":
            parts.append(f"COUNT={count}")
            replaced = True
        else:
            parts.append(part)
    if not replaced:
        parts.append(f"COUNT={count}")
    return ";".join(parts)


def _without_count(rrule: str) -> str:
    return ";".join(
        part for part in rrule.split(";") if part and part.split("=", 1)[0].upper() != "COUNT"
    )


def _remaining_count(rrule: str, start: TimePoint, split: TimePoint) -> int | None:
    match = _COUNT_RE.search(rrule)
    if match is None:
        return None
    total = int(match.group(1))
    dtstart = _rule_datetime(start)
    split_dt = _rule_datetime(split)
    try:
        rule = rrulestr(rrule, dtstart=dtstart)
    except (ValueError, TypeError):
        return max(total, 1)
    before = 0
    try:
        for instant in rule:
            if instant >= split_dt:
                break
            before += 1
            if before >= total:
                break
    except (ValueError, TypeError):
        return max(total, 1)
    remaining = total - before
    return remaining if remaining > 0 else 1


def _rule_datetime(point: TimePoint) -> datetime:
    if point.is_all_day or point.time_type is TimeType.FLOATING:
        return point.local
    if point.time_type is TimeType.UTC:
        return point.utc
    if point.tzid:
        return point.local.replace(tzinfo=ZoneInfo(point.tzid))
    return point.utc


def _shift_dtend(
    component: CalComponent,
    old_start: TimePoint,
    new_start: TimePoint,
    default_tzid: str,
    tz_map: dict[str, CalComponent],
) -> None:
    end_prop = component.get("DTEND")
    if end_prop is None:
        return
    end_point = classify_prop(end_prop, default_tzid=default_tzid, tz_map=tz_map)
    delta = end_point.local - old_start.local
    new_end = shift(new_start, delta, default_tzid=default_tzid)
    value, params = format_time_value(new_end)
    component.replace("DTEND", value, params)


def _filter_multi_times(
    component: CalComponent,
    name: str,
    split: TimePoint,
    *,
    keep_before: bool,
    default_tzid: str,
    tz_map: dict[str, CalComponent],
) -> None:
    kept_props: list[CalProp] = []
    for prop in component.get_all(name):
        kept_values: list[str] = []
        for piece in prop.value.split(","):
            piece = piece.strip()
            if not piece:
                continue
            point = classify_prop(
                CalProp(name, prop.params, piece.split("/", 1)[0]),
                default_tzid=default_tzid,
                tz_map=tz_map,
            )
            before = _point_before(point, split)
            after = _point_after(point, split)
            same = not before and not after
            if (keep_before and before) or (not keep_before and (after or same)):
                kept_values.append(piece)
        if kept_values:
            kept_props.append(CalProp(name, prop.params, ",".join(kept_values)))
    component.remove_all(name)
    component.props.extend(kept_props)


def _has_exdate(
    master: CalComponent,
    recurrence_id: str,
    default_tzid: str,
    tz_map: dict[str, CalComponent],
) -> bool:
    for prop in master.get_all("EXDATE"):
        for piece in prop.value.split(","):
            piece = piece.strip()
            if not piece:
                continue
            point = classify_prop(
                CalProp("EXDATE", prop.params, piece.split("/", 1)[0]),
                default_tzid=default_tzid,
                tz_map=tz_map,
            )
            if format_recurrence_id(point) == recurrence_id:
                return True
    return False


def _remove_matching_exdate(
    master: CalComponent,
    recurrence_id: str,
    default_tzid: str,
    tz_map: dict[str, CalComponent],
) -> None:
    kept: list[CalProp] = []
    for prop in master.get_all("EXDATE"):
        values: list[str] = []
        for piece in prop.value.split(","):
            piece = piece.strip()
            if not piece:
                continue
            point = classify_prop(
                CalProp("EXDATE", prop.params, piece.split("/", 1)[0]),
                default_tzid=default_tzid,
                tz_map=tz_map,
            )
            if format_recurrence_id(point) == recurrence_id:
                continue
            values.append(piece)
        if values:
            kept.append(CalProp("EXDATE", prop.params, ",".join(values)))
    master.remove_all("EXDATE")
    master.props.extend(kept)


def _copy_component(component: CalComponent) -> CalComponent:
    return CalComponent(
        name=component.name,
        props=[CalProp(prop.name, prop.params, prop.value) for prop in component.props],
        components=[_copy_component(child) for child in component.components],
    )


def _upsert_after(
    component: CalComponent,
    name: str,
    value: str,
    params: tuple[tuple[str, str], ...],
    *,
    after: str,
) -> None:
    want = name.upper()
    replacement = CalProp(want, params, value)
    for index, prop in enumerate(component.props):
        if prop.name == want:
            component.props[index] = replacement
            return
    for index, prop in enumerate(component.props):
        if prop.name == after:
            component.props.insert(index + 1, replacement)
            return
    component.props.append(replacement)
