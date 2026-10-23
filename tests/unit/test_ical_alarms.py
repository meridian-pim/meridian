"""VALARM 简单/复杂识别：none、simple、以及每一种 complex 原因。"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from meridian.formats.ical.alarms import (
    AlarmSpec,
    apply_alarms,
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
    ("reason", "block", "expected"),
    (
        (
            "two_alarms",
            _simple_block() + _simple_block(trigger="TRIGGER:-PT5M"),
            "simple",
        ),
        (
            "action_audio",
            """BEGIN:VALARM
ACTION:AUDIO
TRIGGER:-PT15M
END:VALARM
""",
            "complex",
        ),
        (
            "action_email",
            """BEGIN:VALARM
ACTION:EMAIL
TRIGGER:-PT15M
DESCRIPTION:Reminder
END:VALARM
""",
            "complex",
        ),
        (
            "absolute_trigger",
            """BEGIN:VALARM
ACTION:DISPLAY
TRIGGER;VALUE=DATE-TIME:20260817T080000Z
DESCRIPTION:Reminder
END:VALARM
""",
            "simple",
        ),
        (
            "repeat",
            _simple_block(extra="REPEAT:2\n"),
            "complex",
        ),
        (
            "duration",
            _simple_block(extra="DURATION:PT5M\n"),
            "complex",
        ),
        (
            "attach",
            _simple_block(extra="ATTACH:http://example.test/beep.wav\n"),
            "complex",
        ),
        (
            "attendee",
            _simple_block(extra="ATTENDEE:mailto:a@example.test\n"),
            "complex",
        ),
        (
            "x_property",
            _simple_block(extra="X-APPLE-DEFAULT-ALARM:TRUE\n"),
            "complex",
        ),
        (
            "description_parameter",
            _simple_block().replace("DESCRIPTION:Reminder", "DESCRIPTION;LANGUAGE=en:Reminder"),
            "complex",
        ),
        (
            "related_end",
            _simple_block(trigger="TRIGGER;RELATED=END:-PT15M"),
            "simple",
        ),
        (
            "after_start",
            _simple_block(trigger="TRIGGER:PT15M"),
            "simple",
        ),
        (
            "non_integer_minutes",
            _simple_block(trigger="TRIGGER:-PT1H1S"),
            "complex",
        ),
    ),
)
def test_alarm_classification(reason: str, block: str, expected: str) -> None:
    view = classify_alarms(_master(block))
    assert view.complexity == expected, reason
    if expected == "complex":
        assert view.reminder_minutes is None
        assert view.alarms == ()
    else:
        assert len(view.alarms) >= 1


def test_korganizer_fixture_is_complex(ics_fixture: Callable[[str], bytes]) -> None:
    parsed = parse(ics_fixture("korganizer-alarm.ics"), default_tzid="UTC")
    view = classify_alarms(parsed.master)
    assert view.complexity == "complex"
    assert view.reminder_minutes is None


def test_apply_reminder_preserves_complex_alarm(ics_fixture: Callable[[str], bytes]) -> None:
    parsed = parse(ics_fixture("korganizer-alarm.ics"), default_tzid="UTC")
    original = next(child for child in parsed.master.components if child.name == "VALARM")
    apply_reminder(parsed.master, 15)
    alarms = [child for child in parsed.master.components if child.name == "VALARM"]
    assert len(alarms) == 2
    assert alarms[0] == original
    apply_reminder(parsed.master, None)
    assert next(child for child in parsed.master.components if child.name == "VALARM") == original


def test_legacy_reminder_patch_edits_only_supported_subset(
    ics_fixture: Callable[[str], bytes],
) -> None:
    raw = ics_fixture("korganizer-alarm.ics")
    original = parse(raw, default_tzid="UTC").master.components[0]
    patched = parse(patch_master(raw, PartialFields(reminder_minutes=10)), default_tzid="UTC")
    assert patched.master.components[0] == original
    view = classify_alarms(patched.master)
    assert view.complexity == "complex"
    assert view.unsupported_count == 1
    assert [(alarm.offset_minutes, alarm.related) for alarm in view.alarms] == [(-10, "START")]

    cleared = parse(
        patch_master(
            patch_master(raw, PartialFields(reminder_minutes=10)),
            PartialFields(reminder_minutes=None),
        ),
        default_tzid="UTC",
    )
    assert len([child for child in cleared.master.components if child.name == "VALARM"]) == 1
    assert classify_alarms(cleared.master).alarms == ()
    assert classify_alarms(cleared.master).unsupported_count == 1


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


def test_edit_multiple_supported_alarms_preserves_complex_alarm() -> None:
    complex_block = """BEGIN:VALARM
ACTION:AUDIO
TRIGGER:-PT3M
ATTACH:CID:beep
X-CLIENT-UNKNOWN:keep-me
END:VALARM
"""
    master = _master(complex_block + _simple_block())
    original_complex = next(child for child in master.components if child.name == "VALARM")
    apply_alarms(
        master,
        [AlarmSpec("relative", -30), AlarmSpec("relative", 15, "END")],
    )
    alarms = [child for child in master.components if child.name == "VALARM"]
    assert alarms[0] == original_complex
    view = classify_alarms(master)
    assert view.complexity == "complex"
    assert view.unsupported_count == 1
    assert [(alarm.offset_minutes, alarm.related) for alarm in view.alarms] == [
        (-30, "START"),
        (15, "END"),
    ]


def test_absolute_display_alarm_uses_utc_trigger() -> None:
    from datetime import UTC

    master = _master("")
    local = datetime(2026, 8, 17, 8, 30, tzinfo=ZoneInfo("Asia/Shanghai"))
    apply_alarms(master, [AlarmSpec("absolute", at=local)])
    trigger = next(child for child in master.components if child.name == "VALARM").get("TRIGGER")
    assert trigger is not None
    assert trigger.value == "20260817T003000Z"
    assert classify_alarms(master).alarms[0].at == local.astimezone(UTC)
