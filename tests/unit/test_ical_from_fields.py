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
