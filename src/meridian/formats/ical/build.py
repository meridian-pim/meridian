"""Highlights 全天 VEVENT 构造。"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from meridian.formats.fold import as_bytes
from meridian.formats.ical.serialize import serialize
from meridian.formats.ical.structure import CalComponent, CalProp, escape_text, parse_tree


def build_highlight_calendar(
    *,
    uid: str,
    summary: str,
    description: str,
    day: date,
    categories: Sequence[str],
    contact_uid: str,
    dtstamp: datetime,
) -> bytes:
    """构造一条 Highlights 全天事件的 VCALENDAR 字节。

    不写 RRULE。空 ``description`` / ``categories`` 时省略对应属性。
    ``dtstamp`` 必须是 timezone-aware，序列化为 UTC ``DTSTAMP``。
    """
    event_props: list[CalProp] = [
        CalProp("UID", (), uid),
        CalProp("DTSTAMP", (), _format_utc_dtstamp(dtstamp)),
        CalProp("DTSTART", (("VALUE", "DATE"),), day.strftime("%Y%m%d")),
        CalProp("DTEND", (("VALUE", "DATE"),), (day + timedelta(days=1)).strftime("%Y%m%d")),
        CalProp("SUMMARY", (), escape_text(summary)),
    ]
    if description:
        event_props.append(CalProp("DESCRIPTION", (), escape_text(description)))
    if categories:
        event_props.append(
            CalProp("CATEGORIES", (), ",".join(escape_text(item) for item in categories))
        )
    event_props.append(CalProp("TRANSP", (), "TRANSPARENT"))
    event_props.append(CalProp("X-MERIDIAN-CONTACT-UID", (), contact_uid))
    tree = CalComponent(
        name="VCALENDAR",
        props=[
            CalProp("PRODID", (), "-//Meridian//Highlights//EN"),
            CalProp("VERSION", (), "2.0"),
            CalProp("CALSCALE", (), "GREGORIAN"),
        ],
        components=[CalComponent(name="VEVENT", props=event_props)],
    )
    return serialize(tree)


def canonical_without_dtstamp(raw: str | bytes) -> bytes:
    """剥离树中全部 ``DTSTAMP`` 后再序列化，避免时间戳漂移影响内容比对。"""
    tree = parse_tree(as_bytes(raw))
    _remove_dtstamp(tree)
    return serialize(tree)


def _format_utc_dtstamp(dtstamp: datetime) -> str:
    if dtstamp.tzinfo is None:
        msg = "dtstamp 必须是 timezone-aware datetime"
        raise ValueError(msg)
    utc = dtstamp.astimezone(ZoneInfo("UTC"))
    return utc.strftime("%Y%m%dT%H%M%SZ")


def _remove_dtstamp(component: CalComponent) -> None:
    component.remove_all("DTSTAMP")
    for child in component.components:
        _remove_dtstamp(child)
