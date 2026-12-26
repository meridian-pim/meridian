"""旧规则的 UNTIL 兼容只影响展开，不修改原始事件。"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from meridian.formats.ical.parse import parse
from meridian.formats.ical.recurrence import expand, recurrence_until
from meridian.formats.ical.serialize import serialize

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("start", "until", "tzid", "expected", "until_utc"),
    [
        (
            "DTSTART;TZID=UTC:20261226T093000",
            "20261228T092959",
            "UTC",
            ["20261226T093000", "20261227T093000"],
            "2026-12-28T09:29:59+00:00",
        ),
        (
            "DTSTART;TZID=America/New_York:20260306T030000",
            "20260308T025959",
            "UTC",
            ["20260306T030000", "20260307T030000"],
            "2026-03-08T06:59:59+00:00",
        ),
        (
            "DTSTART;TZID=America/New_York:20260307T093000",
            "20260309T092959",
            "UTC",
            ["20260307T093000", "20260308T093000"],
            "2026-03-09T13:29:59+00:00",
        ),
        (
            "DTSTART;TZID=America/New_York:20260307T093000",
            "20260309T132959Z",
            "UTC",
            ["20260307T093000", "20260308T093000"],
            "2026-03-09T13:29:59+00:00",
        ),
        (
            "DTSTART:20261226T093000",
            "20261228T092959",
            "Asia/Shanghai",
            ["20261226T093000", "20261227T093000"],
            "2026-12-28T01:29:59+00:00",
        ),
        (
            "DTSTART;VALUE=DATE:20261226",
            "20261227",
            "Asia/Shanghai",
            ["20261226", "20261227"],
            "2026-12-26T16:00:00+00:00",
        ),
    ],
)
def test_legacy_until_preserves_rule_and_expands(
    start: str, until: str, tzid: str, expected: list[str], until_utc: str
) -> None:
    """兼容旧值，规范 UTC 和 floating/DATE 规则仍按原语义展开。"""
    raw = (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\n"
        f"UID:legacy\r\n{start}\r\nRRULE:FREQ=DAILY;UNTIL={until}\r\n"
        "SUMMARY:Legacy\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
    )
    parsed = parse(raw, default_tzid=tzid)
    before = serialize(parsed.tree)
    instances = expand(
        parsed,
        window_start=datetime(2026, 1, 1, tzinfo=ZoneInfo("UTC")),
        window_end=datetime(2027, 1, 1, tzinfo=ZoneInfo("UTC")),
        default_tzid=tzid,
    )
    assert [item.recurrence_id for item in instances] == expected
    assert recurrence_until(parsed, tzid) == datetime.fromisoformat(until_utc)
    assert parsed.rrule == f"FREQ=DAILY;UNTIL={until}"
    assert serialize(parsed.tree) == before
