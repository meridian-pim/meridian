"""from_fields：全天排他 DTEND、PATCH 保 X-*、#tag 糖。"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from meridian.core.errors import InvalidPayloadError
from meridian.formats.ical.from_fields import (
    EventFields,
    PartialFields,
    TaskFields,
    from_event_fields,
    from_task_fields,
    patch_master,
)
from meridian.formats.ical.parse import parse

pytestmark = pytest.mark.unit

_DTSTAMP = datetime(2026, 8, 17, 2, 45, tzinfo=ZoneInfo("UTC"))


def test_all_day_exclusive_dtend() -> None:
    raw = from_event_fields(
        EventFields(summary="全天", dtstart=date(2026, 8, 17), time_type="date"),
        uid="all-day@test",
        dtstamp=_DTSTAMP,
    )
    parsed = parse(raw)
    dtstart = parsed.master.get("DTSTART")
    dtend = parsed.master.get("DTEND")
    assert dtstart is not None and dtend is not None
    assert dtstart.param("VALUE") == "DATE"
    assert dtend.param("VALUE") == "DATE"
    assert dtstart.value == "20260817"
    assert dtend.value == "20260818"
    assert parsed.tree.text("PRODID") == "-//Meridian//REST//EN"
    assert parsed.master.get("DTSTAMP") is not None
    assert parsed.master.get("DTSTAMP").value == "20260817T024500Z"  # type: ignore[union-attr]


def test_all_day_same_day_dtend_still_exclusive() -> None:
    raw = from_event_fields(
        EventFields(
            summary="一天",
            dtstart=date(2026, 8, 17),
            dtend=date(2026, 8, 17),
            time_type="date",
        ),
        uid="same-day@test",
        dtstamp=_DTSTAMP,
    )
    parsed = parse(raw)
    assert parsed.master.get("DTEND") is not None
    assert parsed.master.get("DTEND").value == "20260818"  # type: ignore[union-attr]


def test_patch_keeps_x_apple_and_valarm(ics_fixture: Callable[[str], bytes]) -> None:
    raw = ics_fixture("apple-event-rrule-alarm.ics")
    updated = patch_master(raw, PartialFields(summary="新标题"))
    parsed = parse(updated, default_tzid="Asia/Shanghai")
    assert parsed.summary == "新标题"
    assert "X-APPLE-TRAVEL-ADVISORY-BEHAVIOR" in parsed.x_prop_names
    assert parsed.has_alarms
    assert parsed.categories == ["STUDY", "AMC10", "MATH"]
    assert parsed.rrule == "FREQ=WEEKLY;BYDAY=MO"
    assert any(child.name == "VALARM" for child in parsed.master.components)
    assert b"X-APPLE-TRAVEL-ADVISORY-BEHAVIOR:AUTOMATIC" in updated.replace(b"\r\n", b"\n")


def test_hashtag_stripped_from_summary_and_merged_into_categories() -> None:
    raw = from_event_fields(
        EventFields(
            summary="完成 AMC 数论练习 #study #AMC",
            dtstart=date(2026, 8, 17),
            time_type="date",
            categories=["STUDY"],
        ),
        uid="tag@test",
        dtstamp=_DTSTAMP,
    )
    parsed = parse(raw)
    assert parsed.summary == "完成 AMC 数论练习"
    assert "#" not in (parsed.summary or "")
    assert parsed.categories == ["STUDY", "AMC"]


def test_patch_summary_hashtag_merges_categories(ics_fixture: Callable[[str], bytes]) -> None:
    raw = ics_fixture("apple-event-rrule-alarm.ics")
    updated = patch_master(raw, PartialFields(summary="练习 #focus"))
    parsed = parse(updated, default_tzid="Asia/Shanghai")
    assert parsed.summary == "练习"
    assert "focus" in parsed.categories
    assert "STUDY" in parsed.categories


def test_undated_vtodo() -> None:
    raw = from_task_fields(
        TaskFields(summary="随时做 #inbox"),
        uid="todo@test",
        dtstamp=_DTSTAMP,
    )
    parsed = parse(raw)
    assert parsed.component_type == "VTODO"
    assert parsed.undated
    assert parsed.master.get("DTSTART") is None
    assert parsed.summary == "随时做"
    assert parsed.categories == ["inbox"]


def test_zoned_event_uses_tzid() -> None:
    raw = from_event_fields(
        EventFields(
            summary="zoned",
            dtstart=datetime(2026, 8, 17, 9, 0),  # noqa: DTZ001
            dtend=datetime(2026, 8, 17, 10, 0),  # noqa: DTZ001
            time_type="zoned",
            tzid="Asia/Shanghai",
        ),
        uid="zoned@test",
        dtstamp=_DTSTAMP,
    )
    parsed = parse(raw, default_tzid="Asia/Shanghai")
    start = parsed.master.get("DTSTART")
    assert start is not None
    assert start.param("TZID") == "Asia/Shanghai"
    assert start.value == "20260817T090000"


def test_summary_cr_does_not_inject_description() -> None:
    raw = from_event_fields(
        EventFields(
            summary="Exam\rDESCRIPTION:injected",
            dtstart=date(2026, 8, 17),
            time_type="date",
        ),
        uid="cr@test",
        dtstamp=_DTSTAMP,
    )
    parsed = parse(raw)
    assert parsed.summary is not None
    assert "injected" in parsed.summary
    assert parsed.description is None


def test_event_priority_emits_priority() -> None:
    raw = from_event_fields(
        EventFields(
            summary="p",
            dtstart=date(2026, 8, 17),
            time_type="date",
            priority=1,
        ),
        uid="pri@test",
        dtstamp=_DTSTAMP,
    )
    parsed = parse(raw)
    assert parsed.priority == 1
    assert b"PRIORITY:1" in raw.replace(b"\r\n", b"\n")


def test_status_rejects_cr() -> None:
    with pytest.raises(InvalidPayloadError):
        from_event_fields(
            EventFields(
                summary="x",
                dtstart=date(2026, 8, 17),
                time_type="date",
                status="CONFIRMED\rSUMMARY:x",
            ),
            uid="status-cr@test",
            dtstamp=_DTSTAMP,
        )


def test_patch_todo_due_and_percent() -> None:
    raw = from_task_fields(
        TaskFields(summary="作业", due=date(2026, 8, 20), time_type="date", percent_complete=10),
        uid="due@patch",
        dtstamp=_DTSTAMP,
    )
    updated = patch_master(
        raw,
        PartialFields(
            due=date(2026, 8, 21),
            time_type="date",
            percent_complete=40,
            completed=None,
            status="IN-PROCESS",
            description="note",
            location="home",
            priority=5,
        ),
    )
    parsed = parse(updated)
    assert parsed.master.get("DUE") is not None
    assert parsed.master.get("DUE").value == "20260821"  # type: ignore[union-attr]
    assert parsed.percent_complete == 40
    assert parsed.status == "IN-PROCESS"
    assert parsed.description == "note"
    assert parsed.location == "home"
    assert parsed.priority == 5


def test_patch_clears_todo_due_and_dtstart() -> None:
    raw = from_task_fields(
        TaskFields(
            summary="有日",
            dtstart=date(2026, 8, 18),
            due=date(2026, 8, 19),
            time_type="date",
            percent_complete=20,
        ),
        uid="clear@patch",
        dtstamp=_DTSTAMP,
    )
    updated = patch_master(
        raw,
        PartialFields(dtstart=None, due=None, percent_complete=None, reminder_minutes=None),
    )
    parsed = parse(updated)
    assert parsed.master.get("DTSTART") is None
    assert parsed.master.get("DUE") is None
    assert parsed.master.get("PERCENT-COMPLETE") is None


def test_patch_event_dtend_and_priority() -> None:
    raw = from_event_fields(
        EventFields(
            summary="会",
            dtstart=date(2026, 8, 17),
            time_type="date",
            priority=3,
        ),
        uid="end@patch",
        dtstamp=_DTSTAMP,
    )
    updated = patch_master(
        raw,
        PartialFields(dtend=date(2026, 8, 19), time_type="date", priority=None, rrule="FREQ=DAILY"),
    )
    parsed = parse(updated)
    assert parsed.master.get("DTEND") is not None
    assert parsed.master.get("DTEND").value == "20260819"  # type: ignore[union-attr]
    assert parsed.master.get("PRIORITY") is None
    assert parsed.rrule == "FREQ=DAILY"


def test_patch_event_clears_dtend() -> None:
    raw = from_event_fields(
        EventFields(
            summary="会",
            dtstart=datetime(2026, 8, 17, 9, 0, tzinfo=ZoneInfo("UTC")),
            dtend=datetime(2026, 8, 17, 10, 0, tzinfo=ZoneInfo("UTC")),
            time_type="utc",
        ),
        uid="clear-end@patch",
        dtstamp=_DTSTAMP,
    )
    updated = patch_master(raw, PartialFields(dtend=None))
    parsed = parse(updated)
    assert parsed.master.get("DTEND") is None


def test_patch_rejects_event_without_dtstart() -> None:
    raw = from_event_fields(
        EventFields(summary="会", dtstart=date(2026, 8, 17), time_type="date"),
        uid="no-start@patch",
        dtstamp=_DTSTAMP,
    )
    with pytest.raises(InvalidPayloadError):
        patch_master(raw, PartialFields(dtstart=None))


def test_patch_reminder_minutes() -> None:
    raw = from_event_fields(
        EventFields(summary="会", dtstart=date(2026, 8, 17), time_type="date"),
        uid="alarm@patch",
        dtstamp=_DTSTAMP,
    )
    updated = patch_master(raw, PartialFields(reminder_minutes=15))
    parsed = parse(updated)
    assert parsed.has_alarms
    with pytest.raises(InvalidPayloadError):
        patch_master(raw, PartialFields(reminder_minutes="soon"))  # type: ignore[arg-type]


def test_naive_dtstamp_rejected() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        from_event_fields(
            EventFields(summary="x", dtstart=date(2026, 8, 17), time_type="date"),
            uid="naive@test",
            dtstamp=datetime(2026, 8, 17, 2, 45),  # noqa: DTZ001
        )


def test_patch_completed_and_invalid_time_type() -> None:
    raw = from_task_fields(
        TaskFields(summary="作业", due=date(2026, 8, 20), time_type="date"),
        uid="done@patch",
        dtstamp=_DTSTAMP,
    )
    done = datetime(2026, 8, 18, 12, 0, tzinfo=ZoneInfo("UTC"))
    updated = patch_master(raw, PartialFields(completed=done, percent_complete=100))
    parsed = parse(updated)
    assert parsed.master.get("COMPLETED") is not None
    assert parsed.master.get("COMPLETED").value == "20260818T120000Z"  # type: ignore[union-attr]
    cleared = patch_master(updated, PartialFields(completed=None))
    assert parse(cleared).master.get("COMPLETED") is None
    with pytest.raises(InvalidPayloadError):
        patch_master(raw, PartialFields(time_type="bogus"))


def test_patch_todo_due_requires_time_type_when_undated() -> None:
    raw = from_task_fields(TaskFields(summary="无日"), uid="undated@patch", dtstamp=_DTSTAMP)
    with pytest.raises(InvalidPayloadError, match="time_type"):
        patch_master(raw, PartialFields(due=date(2026, 8, 21)))
    with pytest.raises(InvalidPayloadError, match="time_type"):
        patch_master(raw, PartialFields(dtstart=date(2026, 8, 21)))


def test_patch_rewrites_existing_time_type() -> None:
    raw = from_event_fields(
        EventFields(
            summary="会",
            dtstart=datetime(2026, 8, 17, 9, 0, tzinfo=ZoneInfo("UTC")),
            time_type="utc",
        ),
        uid="rewrite@patch",
        dtstamp=_DTSTAMP,
    )
    updated = patch_master(raw, PartialFields(time_type="date"))
    parsed = parse(updated)
    dtstart = parsed.master.get("DTSTART")
    assert dtstart is not None
    assert dtstart.param("VALUE") == "DATE"
    assert dtstart.value == "20260817"


def test_patch_clears_reminder() -> None:
    raw = from_event_fields(
        EventFields(
            summary="会",
            dtstart=date(2026, 8, 17),
            time_type="date",
            reminder_minutes=10,
        ),
        uid="clear-alarm@patch",
        dtstamp=_DTSTAMP,
    )
    assert parse(raw).has_alarms
    updated = patch_master(raw, PartialFields(reminder_minutes=None))
    assert not parse(updated).has_alarms


def test_create_timed_event_without_explicit_dtend() -> None:
    raw = from_event_fields(
        EventFields(
            summary="会",
            dtstart=datetime(2026, 8, 17, 9, 0, tzinfo=ZoneInfo("UTC")),
            time_type="utc",
            description="desc",
            classification="PRIVATE",
        ),
        uid="no-end@test",
        dtstamp=_DTSTAMP,
    )
    parsed = parse(raw)
    assert parsed.description == "desc"
    assert parsed.master.get("CLASS") is not None


def test_create_rejects_bad_time_type_and_tzid() -> None:
    with pytest.raises(InvalidPayloadError, match="time_type"):
        from_event_fields(
            EventFields(summary="x", dtstart=date(2026, 8, 17), time_type="bogus"),
            uid="bad-kind@test",
            dtstamp=_DTSTAMP,
        )
    with pytest.raises(InvalidPayloadError, match="tzid"):
        from_event_fields(
            EventFields(
                summary="x",
                dtstart=datetime(2026, 8, 17, 9, 0),  # noqa: DTZ001
                time_type="zoned",
            ),
            uid="no-tz@test",
            dtstamp=_DTSTAMP,
        )
    with pytest.raises(InvalidPayloadError, match="tzid"):
        from_event_fields(
            EventFields(
                summary="x",
                dtstart=datetime(2026, 8, 17, 9, 0),  # noqa: DTZ001
                time_type="zoned",
                tzid="Asia/Shanghai;evil",
            ),
            uid="bad-tz@test",
            dtstamp=_DTSTAMP,
        )


def test_create_infers_and_strips_timezones() -> None:
    zoned = from_event_fields(
        EventFields(
            summary="会",
            dtstart=datetime(2026, 8, 17, 9, 0, tzinfo=ZoneInfo("Asia/Shanghai")),
            time_type="zoned",
            tzid="Asia/Shanghai",
        ),
        uid="zoned@test",
        dtstamp=_DTSTAMP,
    )
    assert parse(zoned).master.get("DTSTART") is not None
    floating = from_event_fields(
        EventFields(
            summary="会",
            dtstart=datetime(2026, 8, 17, 9, 0, tzinfo=ZoneInfo("UTC")),
            time_type="floating",
        ),
        uid="float@test",
        dtstamp=_DTSTAMP,
    )
    start = parse(floating).master.get("DTSTART")
    assert start is not None
    assert not start.value.endswith("Z")
    naive_task = from_task_fields(
        TaskFields(
            summary="作业",
            dtstart=datetime(2026, 8, 17, 9, 0),  # noqa: DTZ001
            tzid="Asia/Shanghai",
        ),
        uid="infer@test",
        dtstamp=_DTSTAMP,
    )
    assert parse(naive_task).master.get("DTSTART") is not None


def test_hashtag_only_summary_and_completed() -> None:
    raw = from_task_fields(
        TaskFields(
            summary="#tag",
            completed=datetime(2026, 8, 18, 12, 0),  # noqa: DTZ001
            percent_complete=100,
        ),
        uid="hash@test",
        dtstamp=_DTSTAMP,
    )
    parsed = parse(raw)
    assert parsed.summary is None or parsed.summary == ""
    assert parsed.master.get("COMPLETED") is not None


def test_patch_clears_text_and_categories() -> None:
    raw = from_event_fields(
        EventFields(
            summary="会 #keep",
            dtstart=date(2026, 8, 17),
            time_type="date",
            description="d",
            location="l",
            status="CONFIRMED",
            categories=["work"],
        ),
        uid="clear-text@patch",
        dtstamp=_DTSTAMP,
    )
    updated = patch_master(
        raw,
        PartialFields(
            summary=None,
            description="",
            location=None,
            status="",
            categories=None,
            rrule=None,
        ),
    )
    parsed = parse(updated)
    assert parsed.master.get("SUMMARY") is None
    assert parsed.master.get("DESCRIPTION") is None
    assert parsed.master.get("CATEGORIES") is None
    with pytest.raises(InvalidPayloadError, match="列表"):
        patch_master(raw, PartialFields(categories="work"))  # type: ignore[arg-type]
    with pytest.raises(InvalidPayloadError):
        patch_master(raw, PartialFields(rrule="FREQ=DAILY\nCOUNT=2"))


def test_patch_hashtag_summary_keeps_extra_tags() -> None:
    raw = from_event_fields(
        EventFields(summary="会", dtstart=date(2026, 8, 17), time_type="date"),
        uid="hash-patch@test",
        dtstamp=_DTSTAMP,
    )
    updated = patch_master(raw, PartialFields(summary="#solo"))
    parsed = parse(updated)
    assert parsed.master.get("SUMMARY") is None
    cats = parsed.master.get("CATEGORIES")
    assert cats is not None
    assert "solo" in cats.value.lower()
