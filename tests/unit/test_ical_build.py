"""Highlights iCalendar 构造：全天 DATE、转义、折行、DTSTAMP 剥离。"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from meridian.formats.fold import FOLD_OCTETS, unfold
from meridian.formats.ical.build import build_highlight_calendar, canonical_without_dtstamp
from meridian.formats.ical.parse import parse

pytestmark = pytest.mark.unit

_DTSTAMP = datetime(2026, 8, 17, 2, 45, tzinfo=ZoneInfo("UTC"))
_DAY = date(2025, 8, 17)
_UID = "hl-alice-birthday-2025@meridian"
_CONTACT = "alice@meridian"


def _build(
    *,
    uid: str = _UID,
    summary: str = "Alice 生日",
    description: str = "生于 1998",
    day: date = _DAY,
    categories: Sequence[str] = ("Birthday",),
    contact_uid: str = _CONTACT,
    dtstamp: datetime = _DTSTAMP,
) -> bytes:
    return build_highlight_calendar(
        uid=uid,
        summary=summary,
        description=description,
        day=day,
        categories=categories,
        contact_uid=contact_uid,
        dtstamp=dtstamp,
    )


def test_build_is_parseable_with_highlights_envelope() -> None:
    raw = _build()
    parsed = parse(raw)
    assert parsed.uid == _UID
    assert parsed.tree.text("PRODID") == "-//Meridian//Highlights//EN"
    assert parsed.tree.text("CALSCALE") == "GREGORIAN"
    assert parsed.master.text("TRANSP") == "TRANSPARENT"
    assert parsed.master.text("X-MERIDIAN-CONTACT-UID") == _CONTACT
    assert parsed.rrule is None
    assert b"RRULE" not in raw
    assert parsed.master.get("DTSTAMP") is not None
    assert parsed.master.get("DTSTAMP").value == "20260817T024500Z"  # type: ignore[union-attr]


def test_dtstart_dtend_are_value_date_with_exclusive_next_day() -> None:
    parsed = parse(_build())
    dtstart = parsed.master.get("DTSTART")
    dtend = parsed.master.get("DTEND")
    assert dtstart is not None
    assert dtend is not None
    assert dtstart.param("VALUE") == "DATE"
    assert dtend.param("VALUE") == "DATE"
    assert dtstart.value == "20250817"
    assert dtend.value == "20250818"
    assert parsed.span.start.is_all_day
    assert parsed.span.start.local.date() == _DAY
    assert parsed.span.end.local.date() == date(2025, 8, 18)


def test_text_specials_are_escaped_and_roundtrip_via_parse_text() -> None:
    summary = "Meet; at A, B\\C\nnext"
    description = "note; with, slash\\ and\nnewline"
    raw = _build(summary=summary, description=description)
    lines = unfold(raw)
    summary_line = next(line for line in lines if line.startswith("SUMMARY:"))
    description_line = next(line for line in lines if line.startswith("DESCRIPTION:"))
    assert "\\;" in summary_line and "\\," in summary_line
    assert "\\\\" in summary_line and "\\n" in summary_line
    assert "\\;" in description_line and "\\," in description_line
    parsed = parse(raw)
    assert parsed.master.text("SUMMARY") == summary
    assert parsed.master.text("DESCRIPTION") == description
    assert parsed.summary == summary
    assert parsed.description == description


def test_long_summary_folds_at_75_and_still_parses() -> None:
    summary = "A" * 200
    raw = _build(summary=summary)
    lines = raw.split(b"\r\n")
    first = next(line for line in lines if line.startswith(b"SUMMARY:"))
    idx = lines.index(first)
    assert len(first) <= FOLD_OCTETS
    assert lines[idx + 1].startswith(b" ")
    assert parse(raw).summary == summary


def test_different_dtstamp_bytes_differ_but_canonical_without_dtstamp_matches() -> None:
    first = _build(dtstamp=_DTSTAMP)
    second = _build(dtstamp=datetime(2026, 8, 18, 9, 0, tzinfo=ZoneInfo("Asia/Shanghai")))
    assert first != second
    assert canonical_without_dtstamp(first) == canonical_without_dtstamp(second)
    assert canonical_without_dtstamp(first.decode("utf-8")) == canonical_without_dtstamp(first)
    assert b"DTSTAMP" not in canonical_without_dtstamp(first)


def test_empty_categories_and_description_are_omitted() -> None:
    raw = _build(description="", categories=())
    parsed = parse(raw)
    assert parsed.master.get("DESCRIPTION") is None
    assert parsed.master.get("CATEGORIES") is None
    assert parsed.description is None
    assert parsed.categories == []
    assert b"DESCRIPTION" not in raw
    assert b"CATEGORIES" not in raw


def test_category_comma_is_escaped_and_does_not_split() -> None:
    raw = _build(categories=("Work, Home", "Personal"))
    lines = unfold(raw)
    categories_line = next(line for line in lines if line.startswith("CATEGORIES:"))
    assert "Work\\, Home" in categories_line
    parsed = parse(raw)
    assert parsed.categories == ["Work, Home", "Personal"]


def test_naive_dtstamp_raises_value_error() -> None:
    naive = datetime(2026, 8, 17, 2, 45)  # noqa: DTZ001
    with pytest.raises(ValueError, match="timezone-aware"):
        _build(dtstamp=naive)


def test_canonical_without_dtstamp_works_without_uid() -> None:
    raw = (
        b"BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\n"
        b"DTSTAMP:20260817T024500Z\r\n"
        b"DTSTART;VALUE=DATE:20250817\r\n"
        b"END:VEVENT\r\nEND:VCALENDAR\r\n"
    )
    stripped = canonical_without_dtstamp(raw)
    assert b"DTSTAMP" not in stripped
    assert b"DTSTART;VALUE=DATE:20250817" in stripped
