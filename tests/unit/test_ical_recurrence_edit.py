"""重复编辑范围：this override、this_and_future 拆 UID、EXDATE。"""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from meridian.core.errors import InvalidPayloadError
from meridian.formats.ical.from_fields import EventFields, PartialFields, from_event_fields
from meridian.formats.ical.parse import parse
from meridian.formats.ical.recurrence_edit import (
    delete_this,
    split_this_and_future,
    truncate_this_and_future,
    update_all,
    update_this,
)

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
    assert "UNTIL=20260824T005959Z" in (old.rrule or "")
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


def test_update_existing_override_and_delete_override() -> None:
    raw = _weekly()
    once = update_this(raw, "20260824T090000", PartialFields(summary="first"))
    twice = update_this(once, "20260824T090000", PartialFields(summary="second"))
    parsed = parse(twice, default_tzid="Asia/Shanghai")
    assert len(parsed.overrides) == 1
    assert parsed.overrides[0].text("SUMMARY") == "second"
    deleted = delete_this(twice, "20260824T090000", default_tzid="Asia/Shanghai")
    gone = parse(deleted, default_tzid="Asia/Shanghai")
    assert gone.overrides == []
    assert gone.master.get("EXDATE") is not None


def test_delete_this_is_idempotent_exdate() -> None:
    raw = _weekly()
    first = delete_this(raw, "20260824T090000", default_tzid="Asia/Shanghai")
    second = delete_this(first, "20260824T090000", default_tzid="Asia/Shanghai")
    parsed = parse(second, default_tzid="Asia/Shanghai")
    exdates = parsed.master.get_all("EXDATE")
    values = [item for prop in exdates for item in prop.value.split(",") if item.strip()]
    assert values.count("20260824T090000") == 1


def test_update_this_removes_matching_exdate() -> None:
    raw = _weekly()
    excluded = delete_this(raw, "20260824T090000", default_tzid="Asia/Shanghai")
    restored = update_this(
        excluded, "20260824T090000", PartialFields(summary="back"), default_tzid="Asia/Shanghai"
    )
    parsed = parse(restored, default_tzid="Asia/Shanghai")
    assert parsed.overrides
    assert parsed.master.get("EXDATE") is None


def test_truncate_this_and_future() -> None:
    raw = _weekly()
    updated = truncate_this_and_future(
        raw,
        "20260824T090000",
        dtstamp=_DTSTAMP,
        default_tzid="Asia/Shanghai",
    )
    parsed = parse(updated, default_tzid="Asia/Shanghai")
    assert parsed.rrule is not None
    assert "UNTIL=" in parsed.rrule
    with pytest.raises(InvalidPayloadError, match="非重复"):
        truncate_this_and_future(
            from_event_fields(
                EventFields(
                    summary="once",
                    dtstart=date(2026, 8, 17),
                    time_type="date",
                ),
                uid="once@test",
                dtstamp=_DTSTAMP,
            ),
            "20260818",
        )


def test_split_until_rrule_and_dtstamp() -> None:
    raw = from_event_fields(
        EventFields(
            summary="Weekly",
            dtstart=datetime(2026, 8, 17, 9, 0, tzinfo=ZoneInfo("UTC")),
            dtend=datetime(2026, 8, 17, 10, 0, tzinfo=ZoneInfo("UTC")),
            time_type="utc",
            rrule="FREQ=WEEKLY;UNTIL=20261001T000000Z",
        ),
        uid="until@test",
        dtstamp=_DTSTAMP,
    )
    split = split_this_and_future(
        raw,
        "20260831T090000Z",
        PartialFields(summary="new"),
        new_uid="until-new@test",
        dtstamp=_DTSTAMP,
        default_tzid="UTC",
    )
    old = parse(split.old_raw)
    new = parse(split.new_raw)
    assert "UNTIL=" in (old.rrule or "")
    assert new.summary == "new"
    assert new.master.get("DTSTAMP") is not None


def test_split_last_count_drops_rrule() -> None:
    raw = from_event_fields(
        EventFields(
            summary="Daily",
            dtstart=date(2026, 8, 17),
            time_type="date",
            rrule="FREQ=DAILY;COUNT=2",
        ),
        uid="last@test",
        dtstamp=_DTSTAMP,
    )
    split = split_this_and_future(
        raw,
        "20260818",
        PartialFields(summary="last"),
        new_uid="last-new@test",
        default_tzid="UTC",
    )
    new = parse(split.new_raw)
    assert new.rrule is None
    with pytest.raises(InvalidPayloadError, match="非重复"):
        split_this_and_future(
            from_event_fields(
                EventFields(summary="once", dtstart=date(2026, 8, 17), time_type="date"),
                uid="once2@test",
                dtstamp=_DTSTAMP,
            ),
            "20260818",
            PartialFields(summary="x"),
            new_uid="x@test",
        )


def test_split_moves_future_override_and_filters_exdate() -> None:
    raw = _weekly()
    with_override = update_this(
        raw, "20260907T090000", PartialFields(summary="late"), default_tzid="Asia/Shanghai"
    )
    excluded = delete_this(with_override, "20260831T090000", default_tzid="Asia/Shanghai")
    split = split_this_and_future(
        excluded,
        "20260824T090000",
        PartialFields(summary="future"),
        new_uid="moved@test",
        default_tzid="Asia/Shanghai",
    )
    new = parse(split.new_raw, default_tzid="Asia/Shanghai")
    assert any(child.text("SUMMARY") == "late" for child in new.overrides)
    old = parse(split.old_raw, default_tzid="Asia/Shanghai")
    assert old.overrides == []


def test_update_all_patches_master() -> None:
    raw = _weekly()
    updated = update_all(raw, PartialFields(summary="all"))
    assert parse(updated).summary == "all"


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
