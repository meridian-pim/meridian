"""Highlights 逐年事件的日期、UID 与文案规则（无 IO）。"""

from __future__ import annotations

import calendar
import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from meridian.core.ids import slugify
from meridian.db.types import ContactDateKind, GeneratedKind

# Apple 无年份约定；DTSTART 用该月日落在窗口内每一年，SUMMARY 不写年龄。
PLACEHOLDER_YEAR = 1604

_FALLBACK_NAME = "联系人"
_FALLBACK_CUSTOM_LABEL = "重要日期"
_LEAP_DAY_NOTE = "实际日期为 2 月 29 日"

_UID_PREFIX: dict[ContactDateKind, str] = {
    ContactDateKind.BIRTHDAY: "birthday",
    ContactDateKind.ANNIVERSARY: "anniversary",
    ContactDateKind.CUSTOM: "customdate",
}

_CATEGORY_BY_KIND: dict[ContactDateKind, str] = {
    ContactDateKind.BIRTHDAY: "Birthday",
    ContactDateKind.ANNIVERSARY: "Anniversary",
    ContactDateKind.CUSTOM: "Important Date",
}

_GENERATED_BY_KIND: dict[ContactDateKind, GeneratedKind] = {
    ContactDateKind.BIRTHDAY: GeneratedKind.BIRTHDAY,
    ContactDateKind.ANNIVERSARY: GeneratedKind.ANNIVERSARY,
    ContactDateKind.CUSTOM: GeneratedKind.CUSTOM_DATE,
}


@dataclass(frozen=True, slots=True)
class DateInput:
    """联系人日期输入（无 ORM）。"""

    kind: str
    label: str | None
    year: int | None
    month: int
    day: int


@dataclass(frozen=True, slots=True)
class HighlightTarget:
    """一条窗口年内的派生事件目标。"""

    uid: str
    href: str
    year: int
    day: date
    summary: str
    description: str
    categories: tuple[str, ...]
    generated_kind: str
    contact_uid: str


def window_years(*, today: date, past_years: int, future_years: int) -> tuple[int, ...]:
    """含端点的窗口历年：``[today.year - past, today.year + future]``。"""
    start = today.year - past_years
    end = today.year + future_years
    return tuple(range(start, end + 1))


def observed_date(*, month: int, day: int, year: int) -> date:
    """窗口年内的观测日（DTSTART 的 DATE）。"""
    # 非闰年把 2 月 29 日落到 2 月 28 日，不交给 RRULE/dateutil.
    if month == 2 and day == 29 and not calendar.isleap(year):
        return date(year, 2, 28)
    return date(year, month, day)


def highlight_uid(*, kind: str, contact_uid: str, year: int, label: str | None = None) -> str:
    """确定性 UID：带窗口历年，一年一条。"""
    parsed = _parse_kind(kind)
    if parsed is ContactDateKind.CUSTOM:
        slug = slugify(label or "", fallback="date")
        return f"customdate-{contact_uid}-{slug}-{year}"
    prefix = _UID_PREFIX[parsed] if parsed is not None else kind
    return f"{prefix}-{contact_uid}-{year}"


def highlight_href(uid: str) -> str:
    """由 UID 派生的确定性 href（32 位 hex + ``.ics``）。"""
    digest = hashlib.sha256(uid.encode("utf-8")).hexdigest()[:32]
    return f"{digest}.ics"


def build_targets(
    *,
    contact_uid: str,
    display_name: str,
    dates: Sequence[DateInput],
    tag_names: Sequence[str],
    today: date,
    past_years: int,
    future_years: int,
) -> tuple[HighlightTarget, ...]:
    """按窗口展开联系人日期；未知 kind 跳过；按 (day, uid) 排序。"""
    years = window_years(today=today, past_years=past_years, future_years=future_years)
    name = display_name.strip() or _FALLBACK_NAME
    targets: list[HighlightTarget] = []
    for item in dates:
        kind = _parse_kind(item.kind)
        if kind is None:
            continue
        categories = _categories(tag_names, kind)
        generated_kind = _GENERATED_BY_KIND[kind]
        for event_year in years:
            if item.year is not None and event_year < item.year:
                continue
            day = observed_date(month=item.month, day=item.day, year=event_year)
            uid = highlight_uid(
                kind=item.kind,
                contact_uid=contact_uid,
                year=event_year,
                label=item.label,
            )
            adjusted = item.month == 2 and item.day == 29 and not calendar.isleap(event_year)
            targets.append(
                HighlightTarget(
                    uid=uid,
                    href=highlight_href(uid),
                    year=event_year,
                    day=day,
                    summary=_summary(
                        kind=kind,
                        name=name,
                        label=item.label,
                        origin_year=item.year,
                        event_year=event_year,
                    ),
                    description=_description(
                        kind=kind,
                        origin_year=item.year,
                        adjusted=adjusted,
                    ),
                    categories=categories,
                    generated_kind=generated_kind,
                    contact_uid=contact_uid,
                )
            )
    return tuple(sorted(targets, key=lambda item: (item.day, item.uid)))


def _parse_kind(raw: str) -> ContactDateKind | None:
    try:
        return ContactDateKind(raw)
    except ValueError:
        return None


def _categories(tag_names: Sequence[str], kind: ContactDateKind) -> tuple[str, ...]:
    ordered: list[str] = []
    seen: set[str] = set()
    for name in (*tag_names, _CATEGORY_BY_KIND[kind]):
        if name in seen:
            continue
        seen.add(name)
        ordered.append(name)
    return tuple(ordered)


def _summary(
    *,
    kind: ContactDateKind,
    name: str,
    label: str | None,
    origin_year: int | None,
    event_year: int,
) -> str:
    if kind is ContactDateKind.BIRTHDAY:
        if origin_year is None:
            return f"🎂 {name} 生日"
        return f"🎂 {name} {event_year - origin_year} 岁生日"
    if kind is ContactDateKind.ANNIVERSARY:
        if origin_year is None:
            return f"💍 {name} 纪念日"
        return f"💍 {name} {event_year - origin_year} 周年"
    text = label or _FALLBACK_CUSTOM_LABEL
    if origin_year is None:
        return f"📌 {text}"
    elapsed = event_year - origin_year
    if elapsed >= 1:
        return f"📌 {text} 第{elapsed}年"
    return f"📌 {text}"


def _description(*, kind: ContactDateKind, origin_year: int | None, adjusted: bool) -> str:
    parts: list[str] = []
    if origin_year is not None:
        prefix = "生于" if kind is ContactDateKind.BIRTHDAY else "始于"
        parts.append(f"{prefix} {origin_year}")
    if adjusted:
        parts.append(_LEAP_DAY_NOTE)
    return "\n".join(parts)
