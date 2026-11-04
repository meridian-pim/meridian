"""Highlights 逐年事件的日期、UID 与文案规则（无 IO）。"""

from __future__ import annotations

import calendar
import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from meridian.core.ids import slugify
from meridian.db.types import ContactDateKind, GeneratedKind
from meridian.domain.reminders.templates import render_template

# Apple 无年份约定；DTSTART 用该月日落在窗口内每一年。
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

HIGHLIGHT_TEMPLATE_VARIABLES: tuple[tuple[str, str], ...] = (
    ("name", "联系人显示名称"),
    ("event_name", "日期名称，例如生日、纪念日或自定义名称"),
    ("event_date", "该年度在日历中显示的日期，格式为 YYYY-MM-DD"),
    ("event_year", "本次事件年份"),
    ("origin_year", "出生或起始年份；未填写时为空"),
    ("origin_label", "origin_year 的含义，例如出生年份或起始年份"),
    ("elapsed_years", "经过的整年数；无法计算时为空"),
    ("occurrence", "经过周年数，例如 30周年；无法计算时为空"),
    ("leap_day_note", "闰日调整说明；不适用时为空"),
)

_ALLOWED_TEMPLATE_VARIABLES = tuple(name for name, _description in HIGHLIGHT_TEMPLATE_VARIABLES)
_DEFAULT_SUMMARY_TEMPLATE = (
    "{{ name }} {{ event_name }}{% if occurrence %} [{{ occurrence }}]{% endif %}"
)
_DEFAULT_DESCRIPTION_TEMPLATE = (
    "{{ name }}的{{ event_name }}，日期为 {{ event_date }}。"
    "{% if origin_year %}\n{{ origin_label }}：{{ origin_year }} 年。{% endif %}"
    "{% if occurrence %}\n本次为 {{ occurrence }}。{% endif %}"
    "{% if leap_day_note %}\n{{ leap_day_note }}{% endif %}"
)
DEFAULT_TEMPLATES: dict[str, dict[str, str]] = {
    ContactDateKind.BIRTHDAY.value: {
        "summary_template": _DEFAULT_SUMMARY_TEMPLATE,
        "description_template": _DEFAULT_DESCRIPTION_TEMPLATE,
    },
    ContactDateKind.ANNIVERSARY.value: {
        "summary_template": _DEFAULT_SUMMARY_TEMPLATE,
        "description_template": _DEFAULT_DESCRIPTION_TEMPLATE,
    },
    ContactDateKind.CUSTOM.value: {
        "summary_template": _DEFAULT_SUMMARY_TEMPLATE,
        "description_template": _DEFAULT_DESCRIPTION_TEMPLATE,
    },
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
    templates: Mapping[str, Mapping[str, str]] | None = None,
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
        event_name = (item.label or "").strip() or _event_name(kind)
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
            elapsed_years = event_year - item.year if item.year is not None else None
            occurrence = (
                f"{elapsed_years}周年" if elapsed_years is not None and elapsed_years >= 1 else ""
            )
            variables: dict[str, str | int | None] = {
                "name": name,
                "event_name": event_name,
                "event_date": day.isoformat(),
                "event_year": event_year,
                "origin_year": item.year,
                "origin_label": _origin_label(kind),
                "elapsed_years": elapsed_years,
                "occurrence": occurrence,
                "leap_day_note": _LEAP_DAY_NOTE if adjusted else "",
            }
            template = (templates or DEFAULT_TEMPLATES)[kind.value]
            summary = render_template(
                template["summary_template"],
                variables,
                allowed_variables=_ALLOWED_TEMPLATE_VARIABLES,
            )
            if not summary.strip():
                raise ValueError(f"Highlights {kind.value} 标题模板渲染后不能为空")
            targets.append(
                HighlightTarget(
                    uid=uid,
                    href=highlight_href(uid),
                    year=event_year,
                    day=day,
                    summary=summary,
                    description=render_template(
                        template["description_template"],
                        variables,
                        allowed_variables=_ALLOWED_TEMPLATE_VARIABLES,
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


def _event_name(kind: ContactDateKind) -> str:
    """返回没有自定义名称时使用的事件名。"""
    if kind is ContactDateKind.BIRTHDAY:
        return "生日"
    if kind is ContactDateKind.ANNIVERSARY:
        return "纪念日"
    return _FALLBACK_CUSTOM_LABEL


def _origin_label(kind: ContactDateKind) -> str:
    """返回起始年份对应的说明。"""
    return "出生年份" if kind is ContactDateKind.BIRTHDAY else "起始年份"
