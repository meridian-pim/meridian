"""相对时间与 ISO 8601 解析（adapter 层，不进领域）。"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from meridian.core.clock import get_clock
from meridian.core.errors import InvalidPayloadError

_NEXT_DAYS_RE = re.compile(r"^next\s+(\d+)\s+days$", re.IGNORECASE)
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _zone(tzid: str) -> ZoneInfo:
    try:
        return ZoneInfo(tzid)
    except Exception as exc:
        raise InvalidPayloadError("非法时区", tzid=tzid) from exc


def midnight_on(day: date, tzid: str) -> datetime:
    return datetime(day.year, day.month, day.day, tzinfo=_zone(tzid))


def week_start_date(today: date, week_start: int) -> date:
    """``week_start`` 为 ISO：1=周一 … 7=周日。"""
    start = week_start if 1 <= week_start <= 7 else 1
    delta = (today.isoweekday() - start) % 7
    return today - timedelta(days=delta)


def parse_time_point(value: str, tzid: str) -> datetime:
    """把单个时间词解析成 aware datetime（区间起点）。"""
    start, _end = parse_time_range(value, tzid)
    return start


def parse_optional_range(
    start: str | None,
    end: str | None,
    tzid: str,
    *,
    week_start: int = 1,
    reference_day: date | None = None,
) -> tuple[datetime | None, datetime | None]:
    """``start`` / ``end`` 均可为相对词或 ISO。只给 start 且它是相对区间时，end 用该区间终点。"""
    if start is None and end is None:
        return None, None
    if start is not None and end is None:
        return parse_time_range(
            start.strip(), tzid, week_start=week_start, reference_day=reference_day
        )
    if end is not None and start is None:
        return None, parse_time_range(
            end.strip(), tzid, week_start=week_start, reference_day=reference_day
        )[0]
    if start is None or end is None:
        return None, None
    return (
        parse_time_range(start.strip(), tzid, week_start=week_start, reference_day=reference_day)[
            0
        ],
        parse_time_range(end.strip(), tzid, week_start=week_start, reference_day=reference_day)[0],
    )


def parse_time_range(
    value: str,
    tzid: str,
    *,
    week_start: int = 1,
    reference_day: date | None = None,
) -> tuple[datetime, datetime]:
    """相对短语或 ISO → ``[start, end)``，时区为 ``tzid``。"""
    token = value.strip()
    if not token:
        raise InvalidPayloadError("时间不能为空")
    lowered = token.casefold()
    today = reference_day or get_clock().today_in(tzid)

    if lowered == "today":
        start = midnight_on(today, tzid)
        return start, start + timedelta(days=1)
    if lowered == "tomorrow":
        start = midnight_on(today + timedelta(days=1), tzid)
        return start, start + timedelta(days=1)
    if lowered == "this week":
        start = midnight_on(week_start_date(today, week_start), tzid)
        return start, start + timedelta(days=7)
    next_days = _NEXT_DAYS_RE.fullmatch(token)
    if next_days is not None:
        days = int(next_days.group(1))
        if days < 1:
            raise InvalidPayloadError("next N days 的 N 必须为正整数", value=value)
        start = midnight_on(today, tzid)
        return start, start + timedelta(days=days)

    if _ISO_DATE_RE.fullmatch(token):
        try:
            day = date.fromisoformat(token)
        except ValueError as exc:
            raise InvalidPayloadError("非法日期", value=value) from exc
        start = midnight_on(day, tzid)
        return start, start + timedelta(days=1)

    try:
        parsed = datetime.fromisoformat(token.replace("Z", "+00:00"))
    except ValueError as exc:
        raise InvalidPayloadError(
            "无法解析时间，请用 ISO 8601 或 today / tomorrow / this week / next N days",
            value=value,
        ) from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=_zone(tzid))
    return parsed, parsed + timedelta(seconds=1)


def parse_create_temporal(value: str, tzid: str) -> date | datetime:
    """创建/更新字段：纯日期保持 ``date``（全天），其余解析成 aware datetime。"""
    token = value.strip()
    if not token:
        raise InvalidPayloadError("时间不能为空")
    if _ISO_DATE_RE.fullmatch(token):
        try:
            return date.fromisoformat(token)
        except ValueError as exc:
            raise InvalidPayloadError("非法日期", value=value) from exc
    return parse_time_point(token, tzid)


def infer_time_type(value: date | datetime, tzid: str | None) -> str:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return "floating"
        if tzid:
            return "zoned"
        return "utc"
    return "date"
