"""iCalendar 解析、时间模型、重复展开、规范化、Compat 合并。"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from meridian.core.errors import InvalidPayloadError
from meridian.formats.fold import as_bytes, fold_line
from meridian.formats.ical.canonical import canonical_bytes
from meridian.formats.ical.merge import compat_project, merge
from meridian.formats.ical.parse import ParsedCalendarObject, parse
from meridian.formats.ical.recurrence import expand, format_recurrence_id, recurrence_until
from meridian.formats.ical.serialize import replace_categories, serialize, set_master_text
from meridian.formats.ical.structure import CalProp, format_prop, parse_line, parse_tree
from meridian.formats.ical.timemodel import TimeType, format_time_value, parse_duration

pytestmark = pytest.mark.unit


def test_canonical_is_idempotent_and_crlf() -> None:
    raw = b"BEGIN:VCALENDAR\nVERSION:2.0\nEND:VCALENDAR\n"
    once = canonical_bytes(raw)
    assert once.endswith(b"\r\n")
    assert b"\n" not in once.replace(b"\r\n", b"")
    assert canonical_bytes(once) == once


def test_all_day_exclusive_dtend_roundtrip(ics_fixture: Callable[[str], bytes]) -> None:
    raw = ics_fixture("apple-allday.ics")
    parsed = parse(raw, default_tzid="Asia/Shanghai")
    assert parsed.span.start.is_all_day
    assert parsed.span.start.time_type is TimeType.DATE
    assert parsed.span.start.local.date().isoformat() == "2026-08-17"
    assert parsed.span.end.local.date().isoformat() == "2026-08-18"
    assert "X-APPLE-STRUCTURED-LOCATION" in parsed.x_prop_names
    roundtrip = serialize(parsed.tree)
    again = parse(roundtrip, default_tzid="Asia/Shanghai")
    assert again.span.start.local.date() == parsed.span.start.local.date()
    assert again.span.end.local.date() == parsed.span.end.local.date()
    assert again.master.get("DTEND") is not None
    assert again.master.get("DTEND").param("VALUE") == "DATE"  # type: ignore[union-attr]


def test_floating_vs_zoned() -> None:
    floating = b"""BEGIN:VCALENDAR
BEGIN:VEVENT
UID:f@x
DTSTART:20260817T090000
DTEND:20260817T100000
SUMMARY:float
END:VEVENT
END:VCALENDAR
"""
    zoned = b"""BEGIN:VCALENDAR
BEGIN:VEVENT
UID:z@x
DTSTART;TZID=Asia/Shanghai:20260817T090000
DTEND;TZID=Asia/Shanghai:20260817T100000
SUMMARY:zoned
END:VEVENT
END:VCALENDAR
"""
    f = parse(floating, default_tzid="Asia/Shanghai")
    z = parse(zoned, default_tzid="Asia/Shanghai")
    assert f.span.start.time_type is TimeType.FLOATING
    assert z.span.start.time_type is TimeType.ZONED
    assert f.span.start.utc == z.span.start.utc


def test_missing_dtend_derivation() -> None:
    allday = parse(
        b"BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:a@x\nDTSTART;VALUE=DATE:20260817\n"
        b"SUMMARY:x\nEND:VEVENT\nEND:VCALENDAR\n",
        default_tzid="UTC",
    )
    timed = parse(
        b"BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:b@x\nDTSTART:20260817T090000Z\n"
        b"SUMMARY:x\nEND:VEVENT\nEND:VCALENDAR\n",
        default_tzid="UTC",
    )
    assert allday.span.end.local.date().isoformat() == "2026-08-18"
    assert timed.span.end.utc == timed.span.start.utc


def test_categories_and_x_props_preserved(ics_fixture: Callable[[str], bytes]) -> None:
    raw = ics_fixture("apple-event-rrule-alarm.ics")
    parsed = parse(raw, default_tzid="Asia/Shanghai")
    assert parsed.categories == ["STUDY", "AMC10", "MATH"]
    assert "X-APPLE-TRAVEL-ADVISORY-BEHAVIOR" in parsed.x_prop_names
    assert parsed.has_alarms
    assert parsed.is_recurring


def test_exdate_value_type_mismatch_does_not_exclude() -> None:
    raw = b"""BEGIN:VCALENDAR
BEGIN:VEVENT
UID:ex@x
DTSTART:20260817T090000Z
DTEND:20260817T100000Z
RRULE:FREQ=DAILY;COUNT=3
EXDATE;VALUE=DATE:20260818
SUMMARY:x
END:VEVENT
END:VCALENDAR
"""
    parsed = parse(raw, default_tzid="UTC")
    window_start = datetime(2026, 8, 17, tzinfo=ZoneInfo("UTC"))
    window_end = datetime(2026, 8, 21, tzinfo=ZoneInfo("UTC"))
    occ = expand(parsed, window_start=window_start, window_end=window_end, default_tzid="UTC")
    assert len(occ) == 3


def test_override_replaces_and_can_leave_window(ics_fixture: Callable[[str], bytes]) -> None:
    raw = ics_fixture("apple-override-exdate.ics")
    parsed = parse(raw, default_tzid="Asia/Shanghai")
    window_start = datetime(2026, 8, 17, tzinfo=ZoneInfo("UTC"))
    window_end = datetime(2026, 10, 1, tzinfo=ZoneInfo("UTC"))
    occ = expand(
        parsed,
        window_start=window_start,
        window_end=window_end,
        default_tzid="Asia/Shanghai",
    )
    starts = [
        item.start.local.hour for item in occ if item.start.local.date().isoformat() == "2026-08-31"
    ]
    assert starts == [14]
    excluded = [item for item in occ if item.start.local.date().isoformat() == "2026-08-24"]
    assert excluded == []


def test_dst_weekly_stays_on_local_wall_time() -> None:
    raw = b"""BEGIN:VCALENDAR
BEGIN:VEVENT
UID:dst@x
DTSTART;TZID=America/Toronto:20260301T090000
DTEND;TZID=America/Toronto:20260301T100000
RRULE:FREQ=WEEKLY;COUNT=4
SUMMARY:dst
END:VEVENT
END:VCALENDAR
"""
    parsed = parse(raw, default_tzid="America/Toronto")
    occ = expand(
        parsed,
        window_start=datetime(2026, 3, 1, tzinfo=ZoneInfo("UTC")),
        window_end=datetime(2026, 4, 1, tzinfo=ZoneInfo("UTC")),
        default_tzid="America/Toronto",
    )
    assert [item.start.local.hour for item in occ] == [9, 9, 9, 9]
    utc_hours = {item.start.utc.hour for item in occ}
    assert len(utc_hours) >= 2


def test_expand_caps_at_10000() -> None:
    raw = b"""BEGIN:VCALENDAR
BEGIN:VEVENT
UID:cap@x
DTSTART:20200101T000000Z
RRULE:FREQ=DAILY;COUNT=20000
SUMMARY:cap
END:VEVENT
END:VCALENDAR
"""
    parsed = parse(raw, default_tzid="UTC")
    with pytest.raises(InvalidPayloadError, match="10000"):
        expand(
            parsed,
            window_start=datetime(2020, 1, 1, tzinfo=ZoneInfo("UTC")),
            window_end=datetime(2100, 1, 1, tzinfo=ZoneInfo("UTC")),
            default_tzid="UTC",
            max_instances=10_000,
        )
    # 索引入界不得因 COUNT 过大而抛错；当作无上界。
    assert recurrence_until(parsed, "UTC") is None


def test_expand_allows_exactly_max_instances() -> None:
    raw = b"""BEGIN:VCALENDAR
BEGIN:VEVENT
UID:exact-cap@x
DTSTART:20200101T000000Z
RRULE:FREQ=DAILY;COUNT=5
SUMMARY:cap
END:VEVENT
END:VCALENDAR
"""
    parsed = parse(raw, default_tzid="UTC")
    occ = expand(
        parsed,
        window_start=datetime(2020, 1, 1, tzinfo=ZoneInfo("UTC")),
        window_end=datetime(2020, 1, 10, tzinfo=ZoneInfo("UTC")),
        default_tzid="UTC",
        max_instances=5,
    )
    assert len(occ) == 5


def test_recurrence_until_from_until_param() -> None:
    parsed = parse(
        b"BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:until@x\nDTSTART:20260817T090000Z\n"
        b"RRULE:FREQ=DAILY;UNTIL=20260820T090000Z\nSUMMARY:u\n"
        b"END:VEVENT\nEND:VCALENDAR\n"
    )
    until = recurrence_until(parsed, "UTC")
    assert until == datetime(2026, 8, 20, 9, 0, tzinfo=ZoneInfo("UTC"))


def test_compat_merge_keeps_hidden_fields_for_20_roundtrips(
    ics_fixture: Callable[[str], bytes],
) -> None:
    raw = canonical_bytes(ics_fixture("apple-event-rrule-alarm.ics"))
    merged = raw
    for _ in range(20):
        client = compat_project(merged)
        assert b"CATEGORIES" not in client
        assert b"X-APPLE-TRAVEL-ADVISORY-BEHAVIOR" not in client
        merged = merge(merged, client, "legacy")
    parsed = parse(merged, default_tzid="Asia/Shanghai")
    assert parsed.categories == ["STUDY", "AMC10", "MATH"]
    assert "X-APPLE-TRAVEL-ADVISORY-BEHAVIOR" in parsed.x_prop_names


def test_set_master_text_keeps_x_props(ics_fixture: Callable[[str], bytes]) -> None:
    raw = ics_fixture("apple-event-rrule-alarm.ics")
    updated = set_master_text(raw, "SUMMARY", "新标题")
    parsed = parse(updated, default_tzid="Asia/Shanghai")
    assert parsed.summary == "新标题"
    assert "X-APPLE-TRAVEL-ADVISORY-BEHAVIOR" in parsed.x_prop_names


def test_format_recurrence_id_date() -> None:
    parsed = parse(
        b"BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:a@x\nDTSTART;VALUE=DATE:20260817\n"
        b"SUMMARY:x\nEND:VEVENT\nEND:VCALENDAR\n"
    )
    assert format_recurrence_id(parsed.span.start) == "20260817"
    value, params = format_time_value(parsed.span.start)
    assert value == "20260817"
    assert params == (("VALUE", "DATE"),)


def test_parse_rejects_invalid_payloads() -> None:
    with pytest.raises(InvalidPayloadError):
        parse(b"BEGIN:VEVENT\nUID:x\nDTSTART:20260817T090000Z\nEND:VEVENT\n")
    with pytest.raises(InvalidPayloadError):
        parse(b"BEGIN:VCALENDAR\nVERSION:2.0\nEND:VCALENDAR\n")
    with pytest.raises(InvalidPayloadError):
        parse(
            b"BEGIN:VCALENDAR\nBEGIN:VEVENT\nDTSTART:20260817T090000Z\nEND:VEVENT\nEND:VCALENDAR\n"
        )
    with pytest.raises(InvalidPayloadError):
        parse(
            b"BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:x\nDTSTART:not-a-date\nEND:VEVENT\nEND:VCALENDAR\n"
        )
    with pytest.raises(InvalidPayloadError):
        parse(
            b"BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:x\n"
            b"DTSTART;TZID=No/SuchZone:20260817T090000\n"
            b"END:VEVENT\nEND:VCALENDAR\n"
        )


def test_vtodo_due_only_and_duration() -> None:
    todo = parse(
        b"BEGIN:VCALENDAR\nBEGIN:VTODO\nUID:t@x\nDUE:20260817T180000Z\n"
        b"PERCENT-COMPLETE:40\nPRIORITY:1\nSEQUENCE:2\nCOMPLETED:20260817T100000Z\n"
        b"SUMMARY:task\nEND:VTODO\nEND:VCALENDAR\n",
        default_tzid="UTC",
    )
    assert todo.component_type == "VTODO"
    assert todo.due is not None
    assert todo.percent_complete == 40
    assert todo.priority == 1
    assert todo.sequence == 2
    assert todo.completed_utc is not None

    timed = parse(
        b"BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:d@x\nDTSTART:20260817T090000Z\n"
        b"DURATION:PT1H30M\nSUMMARY:x\nEND:VEVENT\nEND:VCALENDAR\n",
        default_tzid="UTC",
    )
    assert (timed.span.end.utc - timed.span.start.utc).seconds == 5400
    assert parse_duration("-P1DT2H") == parse_duration("P1DT2H") * -1
    with pytest.raises(InvalidPayloadError):
        parse_duration("1 hour")


def test_vtodo_undated_is_allowed() -> None:
    todo = parse(
        b"BEGIN:VCALENDAR\nBEGIN:VTODO\nUID:u@x\nSUMMARY:inbox\nEND:VTODO\nEND:VCALENDAR\n",
        default_tzid="UTC",
    )
    assert todo.component_type == "VTODO"
    assert todo.undated is True
    assert todo.due is None


def test_embedded_vtimezone_unknown_tzid() -> None:
    raw = b"""BEGIN:VCALENDAR
BEGIN:VTIMEZONE
TZID:Meridian/Custom
BEGIN:STANDARD
DTSTART:19700101T000000
TZOFFSETFROM:+0800
TZOFFSETTO:+0800
TZNAME:CST
END:STANDARD
END:VTIMEZONE
BEGIN:VEVENT
UID:tz@x
DTSTART;TZID=Meridian/Custom:20260817T090000
DTEND;TZID=Meridian/Custom:20260817T100000
SUMMARY:custom tz
END:VEVENT
END:VCALENDAR
"""
    parsed = parse(raw, default_tzid="UTC")
    assert parsed.span.start.time_type is TimeType.ZONED
    value, params = format_time_value(parsed.span.start)
    assert params == (("TZID", "Meridian/Custom"),)
    assert "T" in value and not value.endswith("Z")


def test_non_recurring_outside_window_and_rdates() -> None:
    single = parse(
        b"BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:s@x\nDTSTART:20200101T000000Z\n"
        b"DTEND:20200101T010000Z\nSUMMARY:old\nEND:VEVENT\nEND:VCALENDAR\n"
    )
    empty = expand(
        single,
        window_start=datetime(2026, 1, 1, tzinfo=ZoneInfo("UTC")),
        window_end=datetime(2026, 2, 1, tzinfo=ZoneInfo("UTC")),
        default_tzid="UTC",
    )
    assert empty == []
    inside = expand(
        single,
        window_start=datetime(2020, 1, 1, tzinfo=ZoneInfo("UTC")),
        window_end=datetime(2020, 1, 2, tzinfo=ZoneInfo("UTC")),
        default_tzid="UTC",
    )
    assert len(inside) == 1
    assert inside[0].recurrence_id is None

    with_rdate = parse(
        b"BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:r@x\nDTSTART:20260817T090000Z\n"
        b"DTEND:20260817T100000Z\nRDATE:20260820T090000Z,20260821T090000Z\n"
        b"RDATE;VALUE=PERIOD:20260822T090000Z/20260822T100000Z\n"
        b"SUMMARY:r\nEND:VEVENT\nEND:VCALENDAR\n"
    )
    occ = expand(
        with_rdate,
        window_start=datetime(2026, 8, 17, tzinfo=ZoneInfo("UTC")),
        window_end=datetime(2026, 8, 23, tzinfo=ZoneInfo("UTC")),
        default_tzid="UTC",
    )
    assert len(occ) >= 3
    until = recurrence_until(with_rdate, "UTC")
    assert until is not None


def test_all_day_and_floating_rrule() -> None:
    allday = parse(
        b"BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:ad@x\nDTSTART;VALUE=DATE:20260817\n"
        b"RRULE:FREQ=DAILY;COUNT=3\nSUMMARY:ad\nEND:VEVENT\nEND:VCALENDAR\n",
        default_tzid="UTC",
    )
    occ = expand(
        allday,
        window_start=datetime(2026, 8, 17, tzinfo=ZoneInfo("UTC")),
        window_end=datetime(2026, 8, 21, tzinfo=ZoneInfo("UTC")),
        default_tzid="UTC",
    )
    assert [item.recurrence_id for item in occ] == ["20260817", "20260818", "20260819"]

    floating = parse(
        b"BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:fl@x\nDTSTART:20260817T090000\n"
        b"DTEND:20260817T100000\nRRULE:FREQ=DAILY;COUNT=2\nSUMMARY:fl\n"
        b"END:VEVENT\nEND:VCALENDAR\n",
        default_tzid="Asia/Shanghai",
    )
    focc = expand(
        floating,
        window_start=datetime(2026, 8, 16, tzinfo=ZoneInfo("UTC")),
        window_end=datetime(2026, 8, 20, tzinfo=ZoneInfo("UTC")),
        default_tzid="Asia/Shanghai",
    )
    assert len(focc) == 2
    assert format_recurrence_id(focc[0].start).endswith("T090000")
    assert recurrence_until(allday, "UTC") is not None
    infinite = parse(
        b"BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:inf@x\nDTSTART:20260817T090000Z\n"
        b"RRULE:FREQ=DAILY\nSUMMARY:inf\nEND:VEVENT\nEND:VCALENDAR\n"
    )
    assert recurrence_until(infinite, "UTC") is None
    assert recurrence_until(_single_event_without_rrule(), "UTC") is None


def _single_event_without_rrule() -> ParsedCalendarObject:
    return parse(
        b"BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:n@x\nDTSTART:20260817T090000Z\n"
        b"SUMMARY:n\nEND:VEVENT\nEND:VCALENDAR\n"
    )


def test_cancelled_override_and_matching_exdate() -> None:
    raw = b"""BEGIN:VCALENDAR
BEGIN:VEVENT
UID:cx@x
DTSTART:20260817T090000Z
DTEND:20260817T100000Z
RRULE:FREQ=DAILY;COUNT=3
EXDATE:20260818T090000Z
SUMMARY:x
END:VEVENT
BEGIN:VEVENT
UID:cx@x
RECURRENCE-ID:20260819T090000Z
DTSTART:20260819T090000Z
DTEND:20260819T100000Z
STATUS:CANCELLED
SUMMARY:x
END:VEVENT
END:VCALENDAR
"""
    parsed = parse(raw, default_tzid="UTC")
    occ = expand(
        parsed,
        window_start=datetime(2026, 8, 17, tzinfo=ZoneInfo("UTC")),
        window_end=datetime(2026, 8, 21, tzinfo=ZoneInfo("UTC")),
        default_tzid="UTC",
    )
    by_day = {item.start.utc.day: item for item in occ}
    assert 18 not in by_day
    assert by_day[19].is_cancelled is True
    assert by_day[19].is_exception is True


def test_replace_categories_and_remove_summary() -> None:
    raw = b"BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:c@x\nDTSTART:20260817T090000Z\nSUMMARY:t\nCATEGORIES:A\nEND:VEVENT\nEND:VCALENDAR\n"
    filled = replace_categories(raw, ["Math", "Contest"])
    parsed = parse(filled)
    assert parsed.categories == ["Math", "Contest"]
    cleared = replace_categories(filled, [])
    assert parse(cleared).categories == []
    removed = set_master_text(raw, "SUMMARY", None)
    assert parse(removed).summary is None


def test_merge_takes_client_categories_and_overrides(
    ics_fixture: Callable[[str], bytes],
) -> None:
    old = canonical_bytes(ics_fixture("apple-override-exdate.ics"))
    client = set_master_text(compat_project(old), "SUMMARY", "from-client")
    client = replace_categories(client, ["CLIENT"])
    merged = merge(old, client, "legacy")
    parsed = parse(merged, default_tzid="Asia/Shanghai")
    assert parsed.summary == "from-client"
    assert parsed.categories == ["CLIENT"]
    assert parsed.overrides


def test_fold_utf8_and_str_input() -> None:
    assert as_bytes("abc") == b"abc"
    line = "SUMMARY:" + ("测" * 40)
    folded = fold_line(line)
    assert "\r\n " in folded
    tight = fold_line("SUMMARY:" + ("测" * 80), limit=20)
    assert "\r\n " in tight
    empty = canonical_bytes("\n\n")
    assert empty == b""
    utc = parse(
        b"BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:u@x\nDTSTART:20260817T090000Z\n"
        b"SUMMARY:u\nEND:VEVENT\nEND:VCALENDAR\n"
    )
    value, params = format_time_value(utc.span.start)
    assert value.endswith("Z")
    assert params == ()


def test_ical_structure_escapes_and_errors() -> None:
    parsed = parse(
        b"BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:e@x\nDTSTART:20260817T090000Z\n"
        b"SUMMARY:line\\nnext\nCATEGORIES:FOO\\,BAR,BAZ\n"
        b"END:VEVENT\nEND:VCALENDAR\n"
    )
    assert parsed.summary == "line\nnext"
    assert parsed.categories == ["FOO,BAR", "BAZ"]
    with pytest.raises(InvalidPayloadError):
        parse_line("NOCOLON")
    with pytest.raises(InvalidPayloadError):
        parse_tree(b"SUMMARY:orphan\n")
    with pytest.raises(InvalidPayloadError):
        parse_tree(b"BEGIN:VCALENDAR\nBEGIN:VEVENT\n")
    bare = parse_line("X-FOO;BAR;BAZ=1:value")
    assert bare.param("BAR") == ""
    formatted = format_prop(CalProp("X-FOO", (("BAR", ""), ("NOTE", "a,b")), "v"))
    assert ";BAR;" in formatted or formatted.startswith("X-FOO;BAR")
    assert 'NOTE="a,b"' in formatted


def test_merge_client_x_prop_and_override(ics_fixture: Callable[[str], bytes]) -> None:
    old = canonical_bytes(ics_fixture("apple-override-exdate.ics"))
    client = b"""BEGIN:VCALENDAR
BEGIN:VEVENT
UID:apple-override-exdate@meridian.test
DTSTART;TZID=Asia/Shanghai:20260817T090000
DTEND;TZID=Asia/Shanghai:20260817T100000
SUMMARY:Weekly studio
RRULE:FREQ=WEEKLY;COUNT=8
X-CLIENT:1
END:VEVENT
BEGIN:VEVENT
UID:apple-override-exdate@meridian.test
RECURRENCE-ID;TZID=Asia/Shanghai:20260831T090000
DTSTART;TZID=Asia/Shanghai:20260831T160000
DTEND;TZID=Asia/Shanghai:20260831T170000
SUMMARY:moved by client
END:VEVENT
END:VCALENDAR
"""
    parsed = parse(merge(old, client), default_tzid="Asia/Shanghai")
    assert "X-CLIENT" in parsed.x_prop_names
    assert any(child.text("SUMMARY") == "moved by client" for child in parsed.overrides)


@pytest.mark.parametrize(
    "filename",
    (
        "apple-allday.ics",
        "apple-event-rrule-alarm.ics",
        "apple-override-exdate.ics",
    ),
)
def test_apple_ics_serialize_equals_canonical(
    ics_fixture: Callable[[str], bytes], filename: str
) -> None:
    raw = ics_fixture(filename)
    assert serialize(parse(raw).tree) == canonical_bytes(raw)


def test_valarm_roundtrip_preserves_subtree(ics_fixture: Callable[[str], bytes]) -> None:
    raw = ics_fixture("korganizer-alarm.ics")
    parsed = parse(raw, default_tzid="UTC")
    alarms = [child for child in parsed.master.components if child.name == "VALARM"]
    assert len(alarms) == 1
    alarm = alarms[0]
    assert alarm.text("ACTION") == "DISPLAY"
    trigger = alarm.get("TRIGGER")
    assert trigger is not None
    assert trigger.value == "-PT30M"
    assert alarm.text("REPEAT") == "2"
    assert alarm.get("DURATION") is not None
    assert alarm.get("X-KDE-KCALCORE-ENABLED") is not None
    roundtrip = parse(serialize(parsed.tree), default_tzid="UTC")
    again = [child for child in roundtrip.master.components if child.name == "VALARM"]
    assert len(again) == 1
    assert serialize(again[0]) == serialize(alarm)


def test_valarm_absolute_trigger_and_x_apple() -> None:
    raw = b"""BEGIN:VCALENDAR
BEGIN:VEVENT
UID:abs-alarm@x
DTSTART:20260817T090000Z
DTEND:20260817T100000Z
SUMMARY:x
BEGIN:VALARM
ACTION:DISPLAY
TRIGGER;VALUE=DATE-TIME:20260817T080000Z
X-APPLE-DEFAULT-ALARM:TRUE
DESCRIPTION:abs
END:VALARM
END:VEVENT
END:VCALENDAR
"""
    parsed = parse(raw, default_tzid="UTC")
    assert parsed.has_alarms
    alarm = next(child for child in parsed.master.components if child.name == "VALARM")
    trigger = alarm.get("TRIGGER")
    assert trigger is not None
    assert trigger.param("VALUE") == "DATE-TIME"
    assert trigger.value == "20260817T080000Z"
    assert alarm.get("X-APPLE-DEFAULT-ALARM") is not None
    again = parse(serialize(parsed.tree), default_tzid="UTC")
    restored = next(child for child in again.master.components if child.name == "VALARM")
    assert restored.get("TRIGGER") is not None
    assert restored.get("TRIGGER").param("VALUE") == "DATE-TIME"  # type: ignore[union-attr]
    assert restored.get("X-APPLE-DEFAULT-ALARM") is not None


def _matrix_vevent(*, time_type: str, weekly: bool, across_dst: bool) -> bytes:
    day = (date(2026, 3, 1) if weekly else date(2026, 3, 8)) if across_dst else date(2026, 6, 7)
    stamp = day.strftime("%Y%m%d")
    next_day = (day + timedelta(days=1)).strftime("%Y%m%d")
    rrule = "RRULE:FREQ=WEEKLY;COUNT=4\n" if weekly else ""
    if time_type == "date":
        start = f"DTSTART;VALUE=DATE:{stamp}"
        end = f"DTEND;VALUE=DATE:{next_day}"
    elif time_type == "floating":
        start = f"DTSTART:{stamp}T090000"
        end = f"DTEND:{stamp}T100000"
    elif time_type == "zoned":
        start = f"DTSTART;TZID=America/Toronto:{stamp}T090000"
        end = f"DTEND;TZID=America/Toronto:{stamp}T100000"
    else:
        start = f"DTSTART:{stamp}T090000Z"
        end = f"DTEND:{stamp}T100000Z"
    return (
        "BEGIN:VCALENDAR\nBEGIN:VEVENT\n"
        f"UID:matrix-{time_type}-{weekly}-{across_dst}@x\n"
        f"{start}\n{end}\n{rrule}SUMMARY:matrix\n"
        "END:VEVENT\nEND:VCALENDAR\n"
    ).encode()


@pytest.mark.parametrize("time_type", ("date", "floating", "zoned", "utc"))
@pytest.mark.parametrize("recurrence", ("single", "weekly"))
@pytest.mark.parametrize("across_dst", (False, True))
def test_time_type_dst_matrix(time_type: str, recurrence: str, across_dst: bool) -> None:
    weekly = recurrence == "weekly"
    parsed = parse(
        _matrix_vevent(time_type=time_type, weekly=weekly, across_dst=across_dst),
        default_tzid="America/Toronto",
    )
    if across_dst:
        window_start = datetime(2026, 3, 1, tzinfo=ZoneInfo("UTC"))
        window_end = datetime(2026, 4, 1, tzinfo=ZoneInfo("UTC"))
    else:
        window_start = datetime(2026, 6, 1, tzinfo=ZoneInfo("UTC"))
        window_end = datetime(2026, 7, 15, tzinfo=ZoneInfo("UTC"))
    occ = expand(
        parsed,
        window_start=window_start,
        window_end=window_end,
        default_tzid="America/Toronto",
    )
    expected = 4 if weekly else 1
    assert len(occ) == expected
    if time_type == "date":
        assert all(item.start.is_all_day for item in occ)
        assert all(item.start.local.hour == 0 for item in occ)
        return
    if time_type in {"floating", "zoned"}:
        assert [item.start.local.hour for item in occ] == [9] * expected
        if weekly and across_dst:
            assert len({item.start.utc.hour for item in occ}) >= 2
        return
    assert [item.start.utc.hour for item in occ] == [9] * expected
    if weekly and across_dst:
        toronto = ZoneInfo("America/Toronto")
        local_hours = {item.start.utc.astimezone(toronto).hour for item in occ}
        assert len(local_hours) >= 2
