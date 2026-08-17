"""DATE / FLOATING / ZONED / UTC 判定与 DTEND 推导。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, tzinfo
from enum import StrEnum
from io import StringIO
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dateutil.tz import tzical

from meridian.core.errors import InvalidPayloadError
from meridian.formats.ical.structure import CalComponent, CalProp, serialize_tree

_DT_RE = re.compile(r"^(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})(\d{2}))?(Z)?$")
_DURATION_RE = re.compile(
    r"^(?P<sign>-)?P(?:(?P<weeks>\d+)W)?(?:(?P<days>\d+)D)?"
    r"(?:T(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+)S)?)?$"
)


class TimeType(StrEnum):
    DATE = "date"
    FLOATING = "floating"
    ZONED = "zoned"
    UTC = "utc"


@dataclass(frozen=True, slots=True)
class TimePoint:
    time_type: TimeType
    tzid: str | None
    local: datetime
    utc: datetime
    is_all_day: bool

    @property
    def as_date(self) -> date:
        return self.local.date()


@dataclass(frozen=True, slots=True)
class TimeSpan:
    start: TimePoint
    end: TimePoint


def classify_prop(
    prop: CalProp,
    *,
    default_tzid: str,
    tz_map: dict[str, CalComponent],
) -> TimePoint:
    value_type = (prop.param("VALUE") or "").upper()
    tzid = prop.param("TZID")
    match = _DT_RE.match(prop.value)
    if match is None:
        msg = f"无法解析日期时间: {prop.value}"
        raise InvalidPayloadError(msg)

    year, month, day, hour, minute, second, zulu = match.groups()
    is_date = value_type == "DATE" or hour is None
    if is_date:
        local = datetime(int(year), int(month), int(day))  # noqa: DTZ001
        utc = local.replace(tzinfo=ZoneInfo(default_tzid)).astimezone(ZoneInfo("UTC"))
        return TimePoint(TimeType.DATE, None, local, utc, True)

    local = datetime(  # noqa: DTZ001
        int(year), int(month), int(day), int(hour), int(minute), int(second)
    )
    if zulu:
        utc = local.replace(tzinfo=ZoneInfo("UTC"))
        return TimePoint(TimeType.UTC, "UTC", local, utc, False)
    if tzid:
        tzinfo = resolve_tzid(tzid, tz_map)
        utc = local.replace(tzinfo=tzinfo).astimezone(ZoneInfo("UTC"))
        return TimePoint(TimeType.ZONED, tzid, local, utc, False)
    utc = local.replace(tzinfo=ZoneInfo(default_tzid)).astimezone(ZoneInfo("UTC"))
    return TimePoint(TimeType.FLOATING, None, local, utc, False)


def resolve_tzid(tzid: str, tz_map: dict[str, CalComponent]) -> tzinfo:
    try:
        return ZoneInfo(tzid)
    except (ZoneInfoNotFoundError, KeyError):
        component = tz_map.get(tzid)
        if component is None:
            msg = f"未知 TZID 且无内嵌 VTIMEZONE: {tzid}"
            raise InvalidPayloadError(msg) from None
        blob = serialize_tree(component).decode("utf-8")
        parsed = tzical(StringIO(blob))
        try:
            resolved = parsed.get(tzid)
        except Exception:
            resolved = parsed.get()
        if resolved is None:
            msg = f"内嵌 VTIMEZONE 无法解析: {tzid}"
            raise InvalidPayloadError(msg) from None
        return resolved


def parse_duration(value: str) -> timedelta:
    match = _DURATION_RE.match(value)
    if match is None:
        msg = f"无法解析 DURATION: {value}"
        raise InvalidPayloadError(msg)
    sign = -1 if match.group("sign") else 1
    weeks = int(match.group("weeks") or 0)
    days = int(match.group("days") or 0)
    hours = int(match.group("hours") or 0)
    minutes = int(match.group("minutes") or 0)
    seconds = int(match.group("seconds") or 0)
    delta = timedelta(weeks=weeks, days=days, hours=hours, minutes=minutes, seconds=seconds)
    return sign * delta


def derive_end(
    start: TimePoint,
    *,
    dtend: CalProp | None,
    duration: CalProp | None,
    default_tzid: str,
    tz_map: dict[str, CalComponent],
) -> TimePoint:
    if dtend is not None:
        return classify_prop(dtend, default_tzid=default_tzid, tz_map=tz_map)
    if duration is not None:
        delta = parse_duration(duration.value)
        return shift(start, delta, default_tzid=default_tzid)
    if start.is_all_day:
        return shift(start, timedelta(days=1), default_tzid=default_tzid)
    return start


def shift(point: TimePoint, delta: timedelta, *, default_tzid: str) -> TimePoint:
    local = point.local + delta
    if point.is_all_day:
        utc = local.replace(tzinfo=ZoneInfo(default_tzid)).astimezone(ZoneInfo("UTC"))
        return TimePoint(TimeType.DATE, None, local, utc, True)
    if point.time_type == TimeType.UTC:
        utc = local.replace(tzinfo=ZoneInfo("UTC"))
        return TimePoint(TimeType.UTC, "UTC", local, utc, False)
    if point.time_type == TimeType.ZONED and point.tzid:
        try:
            tzinfo = ZoneInfo(point.tzid)
        except ZoneInfoNotFoundError:
            tzinfo = ZoneInfo("UTC")
        utc = local.replace(tzinfo=tzinfo).astimezone(ZoneInfo("UTC"))
        return TimePoint(TimeType.ZONED, point.tzid, local, utc, False)
    utc = local.replace(tzinfo=ZoneInfo(default_tzid)).astimezone(ZoneInfo("UTC"))
    return TimePoint(TimeType.FLOATING, None, local, utc, False)


def vtimezone_map(tree: CalComponent) -> dict[str, CalComponent]:
    mapping: dict[str, CalComponent] = {}
    for component in tree.components:
        if component.name != "VTIMEZONE":
            continue
        tzid_prop = component.get("TZID")
        if tzid_prop is not None:
            mapping[tzid_prop.value] = component
    return mapping


def format_time_value(point: TimePoint) -> tuple[str, tuple[tuple[str, str], ...]]:
    if point.is_all_day:
        return point.local.strftime("%Y%m%d"), (("VALUE", "DATE"),)
    if point.time_type == TimeType.UTC:
        return point.local.strftime("%Y%m%dT%H%M%SZ"), ()
    value = point.local.strftime("%Y%m%dT%H%M%S")
    if point.time_type == TimeType.ZONED and point.tzid:
        return value, (("TZID", point.tzid),)
    return value, ()
