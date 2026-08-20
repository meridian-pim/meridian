"""VALARM 简单/复杂识别：none、simple、以及每一种 complex 原因。"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from meridian.core.errors import InvalidPayloadError
from meridian.formats.ical.alarms import (
    COMPLEX_ALARM_MESSAGE,
    apply_reminder,
    classify_alarms,
    format_relative_trigger,
)
from meridian.formats.ical.from_fields import (
    EventFields,
    PartialFields,
    from_event_fields,
    patch_master,
)
from meridian.formats.ical.parse import parse
from meridian.formats.ical.structure import CalComponent
from meridian.formats.ical.timemodel import parse_duration

pytestmark = pytest.mark.unit

_DTSTAMP = datetime(2026, 8, 17, 2, 45, tzinfo=ZoneInfo("UTC"))


def _master(alarm_block: str) -> CalComponent:
    raw = f"""BEGIN:VCALENDAR
BEGIN:VEVENT
UID:alarm-unit@test
DTSTART:20260817T090000Z
DTEND:20260817T100000Z
SUMMARY:x
{alarm_block}END:VEVENT
END:VCALENDAR
"""
    return parse(raw.encode()).master


def _simple_block(*, extra: str = "", trigger: str = "TRIGGER:-PT15M") -> str:
    return f"""BEGIN:VALARM
ACTION:DISPLAY
{trigger}
DESCRIPTION:Reminder
{extra}END:VALARM
"""


def test_no_valarm_is_none() -> None:
    view = classify_alarms(_master(""))
    assert view.complexity == "none"
    assert view.reminder_minutes is None


def test_apple_fixture_is_simple_one_hour(
    ics_fixture: Callable[[str], bytes],
) -> None:
    parsed = parse(ics_fixture("apple-event-rrule-alarm.ics"), default_tzid="Asia/Shanghai")
    view = classify_alarms(parsed.master)
    assert view.complexity == "simple"
    assert view.reminder_minutes == 60


def test_simple_display_relative_trigger() -> None:
    view = classify_alarms(_master(_simple_block()))
    assert view.complexity == "simple"
    assert view.reminder_minutes == 15


def test_simple_zero_minutes_is_at_start() -> None:
    view = classify_alarms(_master(_simple_block(trigger="TRIGGER:PT0S")))
    assert view.complexity == "simple"
    assert view.reminder_minutes == 0


def test_simple_explicit_duration_and_related_start() -> None:
    view = classify_alarms(
        _master(_simple_block(trigger="TRIGGER;VALUE=DURATION;RELATED=START:-PT1H"))
    )
    assert view.complexity == "simple"
    assert view.reminder_minutes == 60


@pytest.mark.parametrize(
    ("reason", "block"),
    (
        (
            "two_alarms",
            _simple_block() + _simple_block(trigger="TRIGGER:-PT5M"),
        ),
        (
            "action_audio",
            """BEGIN:VALARM
ACTION:AUDIO
TRIGGER:-PT15M
END:VALARM
""",
        ),
        (
            "action_email",
            """BEGIN:VALARM
ACTION:EMAIL
TRIGGER:-PT15M
DESCRIPTION:Reminder
END:VALARM
""",
        ),
        (
            "absolute_trigger",
            """BEGIN:VALARM
ACTION:DISPLAY
TRIGGER;VALUE=DATE-TIME:20260817T080000Z
DESCRIPTION:Reminder
END:VALARM
""",
        ),
        (
            "repeat",
            _simple_block(extra="REPEAT:2\n"),
        ),
        (
            "duration",
            _simple_block(extra="DURATION:PT5M\n"),
        ),
        (
            "attach",
            _simple_block(extra="ATTACH:http://example.test/beep.wav\n"),
        ),
        (
            "attendee",
            _simple_block(extra="ATTENDEE:mailto:a@example.test\n"),
        ),
        (
            "x_property",
            _simple_block(extra="X-APPLE-DEFAULT-ALARM:TRUE\n"),
        ),
        (
            "related_end",
            _simple_block(trigger="TRIGGER;RELATED=END:-PT15M"),
        ),
        (
            "after_start",
            _simple_block(trigger="TRIGGER:PT15M"),
        ),
        (
            "non_integer_minutes",
            _simple_block(trigger="TRIGGER:-PT1H1S"),
        ),
    ),
)
def test_each_complex_reason(reason: str, block: str) -> None:
    view = classify_alarms(_master(block))
    assert view.complexity == "complex", reason
    assert view.reminder_minutes is None


def test_korganizer_fixture_is_complex(ics_fixture: Callable[[str], bytes]) -> None:
    parsed = parse(ics_fixture("korganizer-alarm.ics"), default_tzid="UTC")
    view = classify_alarms(parsed.master)
    assert view.complexity == "complex"
    assert view.reminder_minutes is None


def test_apply_reminder_rejected_when_complex(ics_fixture: Callable[[str], bytes]) -> None:
    parsed = parse(ics_fixture("korganizer-alarm.ics"), default_tzid="UTC")
    with pytest.raises(InvalidPayloadError, match="复杂闹钟"):
        apply_reminder(parsed.master, 15)
    with pytest.raises(InvalidPayloadError, match="复杂闹钟") as exc_info:
        apply_reminder(parsed.master, None)
    assert exc_info.value.message == COMPLEX_ALARM_MESSAGE


def test_create_and_patch_simple_alarm_roundtrip() -> None:
    raw = from_event_fields(
        EventFields(
            summary="with alarm",
            dtstart=date(2026, 8, 17),
            time_type="date",
            reminder_minutes=90,
        ),
        uid="alarm-create@test",
        dtstamp=_DTSTAMP,
    )
    parsed = parse(raw)
    view = classify_alarms(parsed.master)
    assert view.complexity == "simple"
    assert view.reminder_minutes == 90
    assert parsed.has_alarms
    alarm = next(child for child in parsed.master.components if child.name == "VALARM")
    assert alarm.text("ACTION") == "DISPLAY"
    trigger = alarm.get("TRIGGER")
    assert trigger is not None
    assert parse_duration(trigger.value) == parse_duration(format_relative_trigger(90))

    updated = patch_master(raw, PartialFields(summary="renamed"))
    again = parse(updated)
    assert again.summary == "renamed"
    assert classify_alarms(again.master).reminder_minutes == 90
    assert b"BEGIN:VALARM" in updated

    cleared = patch_master(updated, PartialFields(reminder_minutes=None))
    gone = parse(cleared)
    assert classify_alarms(gone.master).complexity == "none"
    assert not gone.has_alarms


def test_patch_apple_alarm_keeps_x_apple(
    ics_fixture: Callable[[str], bytes],
) -> None:
    raw = ics_fixture("apple-event-rrule-alarm.ics")
    updated = patch_master(raw, PartialFields(reminder_minutes=30))
    parsed = parse(updated, default_tzid="Asia/Shanghai")
    assert parsed.summary == "AMC 数论练习"
    assert "X-APPLE-TRAVEL-ADVISORY-BEHAVIOR" in parsed.x_prop_names
    assert classify_alarms(parsed.master).reminder_minutes == 30
    assert b"X-APPLE-TRAVEL-ADVISORY-BEHAVIOR:AUTOMATIC" in updated.replace(b"\r\n", b"\n")


def test_format_relative_trigger_matches_parse_duration() -> None:
    assert format_relative_trigger(0) == "PT0S"
    assert format_relative_trigger(60) == "-PT1H"
    assert format_relative_trigger(1440) == "-P1D"
    assert parse_duration(format_relative_trigger(90)).total_seconds() == -90 * 60
