"""raw_ical → ParsedCalendarObject。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from meridian.core.errors import InvalidPayloadError
from meridian.formats.fold import as_bytes
from meridian.formats.ical.structure import (
    CalComponent,
    find_main_components,
    parse_tree,
    split_csv,
)
from meridian.formats.ical.timemodel import (
    TimePoint,
    TimeSpan,
    TimeType,
    classify_prop,
    derive_end,
    vtimezone_map,
)


@dataclass
class ParsedCalendarObject:
    tree: CalComponent
    uid: str
    component_type: str
    master: CalComponent
    overrides: list[CalComponent]
    categories: list[str]
    summary: str | None
    description: str | None
    location: str | None
    status: str | None
    priority: int | None
    classification: str | None
    sequence: int
    span: TimeSpan
    due: TimePoint | None
    completed_utc: datetime | None
    percent_complete: int | None
    rrule: str | None
    rdates: list[TimePoint]
    exdates: list[TimePoint]
    has_alarms: bool
    x_prop_names: tuple[str, ...]
    is_recurring: bool
    undated: bool = False


# 调用方应传入 snapshot ``users.default_tzid``；此处 ``UTC`` 仅作纯函数兜底。
def parse(raw: str | bytes, *, default_tzid: str = "UTC") -> ParsedCalendarObject:
    tree = parse_tree(as_bytes(raw))
    if tree.name != "VCALENDAR":
        raise InvalidPayloadError("根组件必须是 VCALENDAR")
    mains = find_main_components(tree)
    if not mains:
        raise InvalidPayloadError("缺少 VEVENT / VTODO / VJOURNAL")

    masters = [comp for comp in mains if comp.get("RECURRENCE-ID") is None]
    overrides = [comp for comp in mains if comp.get("RECURRENCE-ID") is not None]
    if not masters:
        raise InvalidPayloadError("缺少不含 RECURRENCE-ID 的主组件")
    master = masters[0]
    component_type = master.name
    uid = master.text("UID")
    if not uid:
        raise InvalidPayloadError("缺少 UID")

    tz_map = vtimezone_map(tree)
    start_prop = master.get("DTSTART")
    due: TimePoint | None
    undated = False
    if start_prop is None:
        due_prop = master.get("DUE")
        if due_prop is None:
            if component_type != "VTODO":
                raise InvalidPayloadError("缺少 DTSTART")
            # RFC 4791 §9.9：无 DTSTART/DUE/COMPLETED/CREATED 的 VTODO 匹配任意 time-range
            undated = True
            start = _undated_anchor(default_tzid)
            end = start
            due = None
        else:
            start = classify_prop(due_prop, default_tzid=default_tzid, tz_map=tz_map)
            end = start
            due = start
    else:
        start = classify_prop(start_prop, default_tzid=default_tzid, tz_map=tz_map)
        end = derive_end(
            start,
            dtend=master.get("DTEND"),
            duration=master.get("DURATION"),
            default_tzid=default_tzid,
            tz_map=tz_map,
        )
        due_prop = master.get("DUE")
        due = (
            classify_prop(due_prop, default_tzid=default_tzid, tz_map=tz_map)
            if due_prop is not None
            else None
        )

    completed_utc = None
    completed_prop = master.get("COMPLETED")
    if completed_prop is not None:
        completed_utc = classify_prop(completed_prop, default_tzid=default_tzid, tz_map=tz_map).utc

    percent = None
    percent_prop = master.get("PERCENT-COMPLETE")
    if percent_prop is not None and percent_prop.value.isdigit():
        percent = int(percent_prop.value)

    priority = None
    priority_prop = master.get("PRIORITY")
    if priority_prop is not None and priority_prop.value.isdigit():
        priority = int(priority_prop.value)

    sequence = 0
    seq_prop = master.get("SEQUENCE")
    if seq_prop is not None and seq_prop.value.isdigit():
        sequence = int(seq_prop.value)

    categories_prop = master.get("CATEGORIES")
    categories = split_csv(categories_prop.value) if categories_prop else []

    rrule = master.text("RRULE")
    rdates = _multi_times(master, "RDATE", default_tzid, tz_map)
    exdates = _multi_times(master, "EXDATE", default_tzid, tz_map)
    is_recurring = bool(rrule or rdates or overrides)

    x_names = tuple(sorted({prop.name for prop in master.props if prop.name.startswith("X-")}))
    has_alarms = any(child.name == "VALARM" for child in master.components)

    return ParsedCalendarObject(
        tree=tree,
        uid=uid,
        component_type=component_type,
        master=master,
        overrides=overrides,
        categories=categories,
        summary=master.text("SUMMARY"),
        description=master.text("DESCRIPTION"),
        location=master.text("LOCATION"),
        status=master.text("STATUS"),
        priority=priority,
        classification=master.text("CLASS"),
        sequence=sequence,
        span=TimeSpan(start=start, end=end),
        due=due,
        completed_utc=completed_utc,
        percent_complete=percent,
        rrule=rrule,
        rdates=rdates,
        exdates=exdates,
        has_alarms=has_alarms,
        x_prop_names=x_names,
        is_recurring=is_recurring,
        undated=undated,
    )


def _undated_anchor(default_tzid: str) -> TimePoint:
    local = datetime(1970, 1, 1)  # noqa: DTZ001
    utc = local.replace(tzinfo=ZoneInfo(default_tzid)).astimezone(ZoneInfo("UTC"))
    return TimePoint(TimeType.FLOATING, None, local, utc, False)


def _multi_times(
    component: CalComponent,
    name: str,
    default_tzid: str,
    tz_map: dict[str, CalComponent],
) -> list[TimePoint]:
    points: list[TimePoint] = []
    for prop in component.get_all(name):
        for piece in prop.value.split(","):
            piece = piece.strip()
            if not piece:
                continue
            # RDATE;VALUE=PERIOD → start/end，只用起点
            start = piece.split("/", 1)[0]
            fake = type(prop)(prop.name, prop.params, start)
            points.append(classify_prop(fake, default_tzid=default_tzid, tz_map=tz_map))
    return points
