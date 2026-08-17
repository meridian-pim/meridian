"""RRULE / RDATE / EXDATE / RECURRENCE-ID 展开。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from dateutil.rrule import rrulestr

from meridian.formats.ical.parse import ParsedCalendarObject
from meridian.formats.ical.timemodel import TimePoint, TimeType, classify_prop, shift, vtimezone_map


@dataclass(frozen=True, slots=True)
class Occurrence:
    recurrence_id: str | None
    start: TimePoint
    end: TimePoint
    is_exception: bool
    is_cancelled: bool


def expand(
    parsed: ParsedCalendarObject,
    *,
    window_start: datetime,
    window_end: datetime,
    default_tzid: str,
    max_instances: int = 10_000,
) -> list[Occurrence]:
    duration = parsed.span.end.utc - parsed.span.start.utc
    if duration < timedelta(0):
        duration = timedelta(0)

    if not parsed.is_recurring:
        start = parsed.span.start
        if _overlaps(start.utc, start.utc + duration, window_start, window_end):
            return [
                Occurrence(
                    recurrence_id=None,
                    start=start,
                    end=parsed.span.end,
                    is_exception=False,
                    is_cancelled=False,
                )
            ]
        return []

    seeds = _rrule_starts(parsed, window_start, window_end, default_tzid, max_instances)
    for extra in parsed.rdates:
        if extra not in seeds:
            seeds.append(extra)

    excluded = {_exdate_key(point) for point in parsed.exdates}
    overrides = _override_map(parsed, default_tzid)

    results: list[Occurrence] = []
    for start in seeds:
        key = _exdate_key(start)
        rid = format_recurrence_id(start)
        if key in excluded and rid not in overrides:
            continue
        if rid in overrides:
            override, cancelled = overrides[rid]
            if not _overlaps(override.start.utc, override.end.utc, window_start, window_end):
                continue
            results.append(
                Occurrence(
                    recurrence_id=rid,
                    start=override.start,
                    end=override.end,
                    is_exception=True,
                    is_cancelled=cancelled,
                )
            )
            continue
        end = shift(start, duration, default_tzid=default_tzid)
        if not _overlaps(start.utc, end.utc, window_start, window_end):
            continue
        results.append(
            Occurrence(
                recurrence_id=rid,
                start=start,
                end=end,
                is_exception=False,
                is_cancelled=False,
            )
        )
        if len(results) >= max_instances:
            break

    results.sort(key=lambda item: item.start.utc)
    return results[:max_instances]


def recurrence_until(parsed: ParsedCalendarObject, default_tzid: str) -> datetime | None:
    if not parsed.rrule:
        if parsed.rdates:
            return max(point.utc for point in parsed.rdates)
        return None
    upper = parsed.rrule.upper()
    if "UNTIL=" not in upper and "COUNT=" not in upper:
        return None
    starts = _rrule_starts(
        parsed,
        datetime(1970, 1, 1, tzinfo=ZoneInfo("UTC")),
        datetime(2100, 1, 1, tzinfo=ZoneInfo("UTC")),
        default_tzid,
        max_instances=10_000,
    )
    if not starts:
        return None
    return max(point.utc for point in starts)


def format_recurrence_id(point: TimePoint) -> str:
    if point.is_all_day:
        return point.local.strftime("%Y%m%d")
    if point.time_type is TimeType.UTC:
        return point.local.strftime("%Y%m%dT%H%M%SZ")
    return point.local.strftime("%Y%m%dT%H%M%S")


def _overlaps(start: datetime, end: datetime, window_start: datetime, window_end: datetime) -> bool:
    # 零长度事件按时间点计入窗口（RFC 5545 允许 DTSTART==DTEND）。
    if end <= start:
        return window_start <= start < window_end
    return start < window_end and end > window_start


def _exdate_key(point: TimePoint) -> tuple[str, datetime | object]:
    if point.is_all_day:
        return ("date", point.as_date)
    return ("datetime", point.utc)


def _rrule_starts(
    parsed: ParsedCalendarObject,
    window_start: datetime,
    window_end: datetime,
    default_tzid: str,
    max_instances: int,
) -> list[TimePoint]:
    if not parsed.rrule:
        return []
    start = parsed.span.start
    dtstart = _rrule_dtstart(start, default_tzid)
    try:
        rule = rrulestr(parsed.rrule, dtstart=dtstart)
    except (ValueError, TypeError):
        return []

    window_lo = _to_rule_space(window_start, start, default_tzid)
    window_hi = _to_rule_space(window_end, start, default_tzid)
    found: list[TimePoint] = []
    for index, instant in enumerate(rule):
        if index >= max_instances:
            break
        if instant > window_hi:
            break
        if instant < window_lo:
            continue
        found.append(_from_rule_space(instant, start, default_tzid))
    return found


def _rrule_dtstart(start: TimePoint, default_tzid: str) -> datetime:
    if start.is_all_day or start.time_type is TimeType.FLOATING:
        return start.local
    if start.time_type is TimeType.UTC:
        return start.utc
    tzid = start.tzid or default_tzid
    try:
        return start.local.replace(tzinfo=ZoneInfo(tzid))
    except Exception:
        return start.utc


def _to_rule_space(instant: datetime, start: TimePoint, default_tzid: str) -> datetime:
    if start.is_all_day or start.time_type is TimeType.FLOATING:
        tz = ZoneInfo(default_tzid)
        return instant.astimezone(tz).replace(tzinfo=None)
    if start.time_type is TimeType.ZONED and start.tzid:
        try:
            return instant.astimezone(ZoneInfo(start.tzid))
        except Exception:
            return instant.astimezone(ZoneInfo("UTC"))
    return instant.astimezone(ZoneInfo("UTC"))


def _from_rule_space(instant: datetime, template: TimePoint, default_tzid: str) -> TimePoint:
    if template.is_all_day:
        local = datetime(instant.year, instant.month, instant.day)  # noqa: DTZ001
        utc = local.replace(tzinfo=ZoneInfo(default_tzid)).astimezone(ZoneInfo("UTC"))
        return TimePoint(TimeType.DATE, None, local, utc, True)
    if template.time_type is TimeType.FLOATING:
        local = instant.replace(tzinfo=None) if instant.tzinfo else instant
        utc = local.replace(tzinfo=ZoneInfo(default_tzid)).astimezone(ZoneInfo("UTC"))
        return TimePoint(TimeType.FLOATING, None, local, utc, False)
    if template.time_type is TimeType.UTC:
        utc = (
            instant.astimezone(ZoneInfo("UTC"))
            if instant.tzinfo
            else instant.replace(tzinfo=ZoneInfo("UTC"))
        )
        naive = utc.replace(tzinfo=None)
        return TimePoint(TimeType.UTC, "UTC", naive, utc, False)
    tzid = template.tzid or default_tzid
    try:
        zoned = (
            instant.astimezone(ZoneInfo(tzid))
            if instant.tzinfo
            else instant.replace(tzinfo=ZoneInfo(tzid))
        )
    except Exception:
        zoned = instant.astimezone(ZoneInfo("UTC"))
        tzid = "UTC"
    local = zoned.replace(tzinfo=None)
    return TimePoint(TimeType.ZONED, tzid, local, zoned.astimezone(ZoneInfo("UTC")), False)


@dataclass
class _Override:
    start: TimePoint
    end: TimePoint


def _override_map(
    parsed: ParsedCalendarObject, default_tzid: str
) -> dict[str, tuple[_Override, bool]]:
    tz_map = vtimezone_map(parsed.tree)
    mapping: dict[str, tuple[_Override, bool]] = {}
    for component in parsed.overrides:
        rid_prop = component.get("RECURRENCE-ID")
        if rid_prop is None:
            continue
        rid_point = classify_prop(rid_prop, default_tzid=default_tzid, tz_map=tz_map)
        rid = format_recurrence_id(rid_point)
        start_prop = component.get("DTSTART")
        start = (
            classify_prop(start_prop, default_tzid=default_tzid, tz_map=tz_map)
            if start_prop is not None
            else rid_point
        )
        end_prop = component.get("DTEND")
        end = (
            classify_prop(end_prop, default_tzid=default_tzid, tz_map=tz_map)
            if end_prop is not None
            else shift(
                start, parsed.span.end.utc - parsed.span.start.utc, default_tzid=default_tzid
            )
        )
        cancelled = (component.text("STATUS") or "").upper() == "CANCELLED"
        mapping[rid] = (_Override(start=start, end=end), cancelled)
    return mapping
