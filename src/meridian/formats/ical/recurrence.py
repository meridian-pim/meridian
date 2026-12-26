"""RRULE / RDATE / EXDATE / RECURRENCE-ID 展开。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from dateutil.rrule import rrulestr

from meridian.core.errors import InvalidPayloadError
from meridian.formats.ical.parse import ParsedCalendarObject
from meridian.formats.ical.structure import CalProp
from meridian.formats.ical.timemodel import (
    TimePoint,
    TimeType,
    classify_prop,
    resolve_tzid,
    shift,
    vtimezone_map,
)

_UNTIL_RE = re.compile(r"(?:^|;)UNTIL=([^;]+)", re.IGNORECASE)
_COUNT_RE = re.compile(r"(?:^|;)COUNT=(\d+)", re.IGNORECASE)
# recurrence_until 用字符串解析 UNTIL/COUNT，避免为索引入界去展开上万次。
# 与描述符 ``occurrence.max_per_resource`` 默认值相同；调用方应传入 snapshot 值。
_UNTIL_EXPAND_CAP = 10_000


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
    # 与描述符 ``occurrence.max_per_resource`` 默认值相同；调用方应传入 snapshot 值。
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
            _append_occurrence(
                results,
                Occurrence(
                    recurrence_id=rid,
                    start=override.start,
                    end=override.end,
                    is_exception=True,
                    is_cancelled=cancelled,
                ),
                max_instances,
            )
            continue
        end = shift(start, duration, default_tzid=default_tzid)
        if not _overlaps(start.utc, end.utc, window_start, window_end):
            continue
        _append_occurrence(
            results,
            Occurrence(
                recurrence_id=rid,
                start=start,
                end=end,
                is_exception=False,
                is_cancelled=False,
            ),
            max_instances,
        )

    results.sort(key=lambda item: item.start.utc)
    return results


def recurrence_until(parsed: ParsedCalendarObject, default_tzid: str) -> datetime | None:
    if not parsed.rrule:
        if parsed.rdates:
            return max(point.utc for point in parsed.rdates)
        return None
    until = _until_from_rrule(parsed.rrule, parsed, default_tzid)
    if until is not None:
        return until
    count = _count_from_rrule(parsed.rrule)
    if count is None:
        return None
    if count > _UNTIL_EXPAND_CAP:
        return None
    starts = _rrule_starts(
        parsed,
        datetime(1970, 1, 1, tzinfo=ZoneInfo("UTC")),
        datetime(2100, 1, 1, tzinfo=ZoneInfo("UTC")),
        default_tzid,
        max_instances=count,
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


def _append_occurrence(results: list[Occurrence], item: Occurrence, max_instances: int) -> None:
    if len(results) >= max_instances:
        raise InvalidPayloadError(_cap_message(max_instances))
    results.append(item)


def _cap_message(max_instances: int) -> str:
    return f"重复展开超过上限 {max_instances} 个实例"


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
        rule = rrulestr(_normalize_legacy_until(parsed, default_tzid), dtstart=dtstart)
    except (ValueError, TypeError):
        return []

    window_lo = _to_rule_space(window_start, start, default_tzid)
    window_hi = _to_rule_space(window_end, start, default_tzid)
    found: list[TimePoint] = []
    for instant in rule:
        if instant > window_hi:
            break
        if instant < window_lo:
            continue
        if len(found) >= max_instances:
            raise InvalidPayloadError(_cap_message(max_instances))
        found.append(_from_rule_space(instant, start, default_tzid))
    return found


def _normalize_legacy_until(parsed: ParsedCalendarObject, default_tzid: str) -> str:
    """展开时兼容旧版带 TZID 但 UNTIL 缺少 Z 的规则，不修改原文。"""
    rrule = parsed.rrule or ""
    if parsed.span.start.time_type is not TimeType.ZONED:
        return rrule
    match = _UNTIL_RE.search(rrule)
    if match is None or re.fullmatch(r"[0-9]{8}T[0-9]{6}", match.group(1)) is None:
        return rrule
    try:
        until = _until_from_rrule(rrule, parsed, default_tzid)
    except (InvalidPayloadError, ValueError):
        return rrule
    if until is None:
        return rrule
    utc_until = until.strftime("%Y%m%dT%H%M%SZ")
    return rrule[: match.start(1)] + utc_until + rrule[match.end(1) :]


def _until_from_rrule(
    rrule: str, parsed: ParsedCalendarObject, default_tzid: str
) -> datetime | None:
    match = _UNTIL_RE.search(rrule)
    if match is None:
        return None
    raw = match.group(1).strip()
    if not raw:
        return None
    tz_map = vtimezone_map(parsed.tree)
    start = parsed.span.start
    params: tuple[tuple[str, str], ...]
    if raw.endswith("Z"):
        params = ()
    elif "T" not in raw:
        params = (("VALUE", "DATE"),)
    elif start.tzid:
        params = (("TZID", start.tzid),)
    else:
        params = ()
    point = classify_prop(CalProp("DTSTART", params, raw), default_tzid=default_tzid, tz_map=tz_map)
    if start.time_type is TimeType.ZONED and start.tzid and not raw.endswith("Z") and "T" in raw:
        # 旧版在拆分点的本地时间减一秒，跳时边界可能产生不存在的本地时间。
        # 使用跳时后的偏移，使截止时间落在边界之前；普通及重复时刻仍沿用原解释。
        zone = resolve_tzid(start.tzid, tz_map)
        roundtrip = point.utc.astimezone(zone).replace(tzinfo=None)
        if roundtrip != point.local:
            alternative = point.local.replace(tzinfo=zone, fold=1).astimezone(ZoneInfo("UTC"))
            return min(point.utc, alternative)
    return point.utc


def _count_from_rrule(rrule: str) -> int | None:
    match = _COUNT_RE.search(rrule)
    if match is None:
        return None
    return int(match.group(1))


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
