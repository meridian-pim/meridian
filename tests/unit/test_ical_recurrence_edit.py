"""重复编辑范围：this override、this_and_future 拆 UID、EXDATE。"""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from meridian.formats.ical.from_fields import EventFields, PartialFields, from_event_fields
from meridian.formats.ical.parse import parse
from meridian.formats.ical.recurrence_edit import delete_this, split_this_and_future, update_this

pytestmark = pytest.mark.unit

_DTSTAMP = datetime(2026, 8, 17, 2, 45, tzinfo=ZoneInfo("UTC"))


def _weekly() -> bytes:
    return from_event_fields(
        EventFields(
            summary="Weekly",
            dtstart=datetime(2026, 8, 17, 9, 0),  # noqa: DTZ001
            dtend=datetime(2026, 8, 17, 10, 0),  # noqa: DTZ001
            time_type="zoned",
            tzid="Asia/Shanghai",
            rrule="FREQ=WEEKLY;COUNT=8",
        ),
        uid="weekly@test",
        dtstamp=_DTSTAMP,
    )


def test_this_override_adds_recurrence_id() -> None:
    raw = _weekly()
    updated = update_this(raw, "20260824T090000", PartialFields(summary="just this"))
    parsed = parse(updated, default_tzid="Asia/Shanghai")
    assert parsed.uid == "weekly@test"
    assert parsed.summary == "Weekly"
    assert len(parsed.overrides) == 1
    override = parsed.overrides[0]
    rid = override.get("RECURRENCE-ID")
    assert rid is not None
    assert rid.value == "20260824T090000"
    assert rid.param("TZID") == "Asia/Shanghai"
    assert override.text("SUMMARY") == "just this"
    assert override.text("UID") == parsed.uid
    assert override.get("RRULE") is None


def test_this_and_future_produces_two_uids() -> None:
    raw = _weekly()
    split = split_this_and_future(
        raw,
        "20260824T090000",
        PartialFields(summary="future title"),
        new_uid="new-uid-1",
        default_tzid="Asia/Shanghai",
    )
    old = parse(split.old_raw, default_tzid="Asia/Shanghai")
    new = parse(split.new_raw, default_tzid="Asia/Shanghai")
    assert old.uid == "weekly@test"
    assert new.uid == "new-uid-1"
    assert old.uid != new.uid
    assert old.summary == "Weekly"
    assert new.summary == "future title"
    assert old.rrule is not None and "UNTIL=" in old.rrule
    assert "20260824T085959" in (old.rrule or "")
    start = new.master.get("DTSTART")
    assert start is not None
    assert start.value == "20260824T090000"
    assert start.param("TZID") == "Asia/Shanghai"


def test_this_delete_adds_exdate_matching_datetime() -> None:
    raw = _weekly()
    updated = delete_this(raw, "20260824T090000", default_tzid="Asia/Shanghai")
    parsed = parse(updated, default_tzid="Asia/Shanghai")
    exdate = parsed.master.get("EXDATE")
    assert exdate is not None
    assert exdate.value == "20260824T090000"
    assert exdate.param("TZID") == "Asia/Shanghai"
    assert parsed.overrides == []


def test_this_delete_allday_uses_value_date() -> None:
    raw = from_event_fields(
        EventFields(
            summary="Daily",
            dtstart=date(2026, 8, 17),
            time_type="date",
            rrule="FREQ=DAILY;COUNT=5",
        ),
        uid="daily@test",
        dtstamp=_DTSTAMP,
    )
    updated = delete_this(raw, "20260818", default_tzid="Asia/Shanghai")
    parsed = parse(updated, default_tzid="Asia/Shanghai")
    exdate = parsed.master.get("EXDATE")
    assert exdate is not None
    assert exdate.param("VALUE") == "DATE"
    assert exdate.value == "20260818"
