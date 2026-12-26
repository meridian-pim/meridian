"""拆分和截断重复事件时，UNTIL 必须与 DTSTART 的时间类型兼容。"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from meridian.formats.ical.from_fields import PartialFields
from meridian.formats.ical.parse import parse
from meridian.formats.ical.recurrence import expand
from meridian.formats.ical.recurrence_edit import split_this_and_future, truncate_this_and_future

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("start", "split_id", "until", "old_ids", "new_ids", "tzid"),
    [
        (
            "DTSTART;TZID=UTC:20261226T093000",
            "20261228T093000",
            "20261228T092959Z",
            ["20261226T093000", "20261227T093000"],
            ["20261228T093000", "20261229T093000", "20261230T093000"],
            "UTC",
        ),
        (
            "DTSTART:20261226T093000Z",
            "20261228T093000Z",
            "20261228T092959Z",
            ["20261226T093000Z", "20261227T093000Z"],
            ["20261228T093000Z", "20261229T093000Z", "20261230T093000Z"],
            "UTC",
        ),
        (
            "DTSTART;TZID=America/New_York:20261030T013000",
            "20261101T013000",
            "20261101T052959Z",
            ["20261030T013000", "20261031T013000"],
            ["20261101T013000", "20261102T013000", "20261103T013000"],
            "America/New_York",
        ),
        (
            "DTSTART;TZID=America/New_York:20260306T030000",
            "20260308T030000",
            "20260308T065959Z",
            ["20260306T030000", "20260307T030000"],
            ["20260308T030000", "20260309T030000", "20260310T030000"],
            "America/New_York",
        ),
        (
            "DTSTART;TZID=America/New_York:20260307T093000",
            "20260309T093000",
            "20260309T132959Z",
            ["20260307T093000", "20260308T093000"],
            ["20260309T093000", "20260310T093000", "20260311T093000"],
            "America/New_York",
        ),
        (
            "DTSTART:20261226T093000",
            "20261228T093000",
            "20261228T092959",
            ["20261226T093000", "20261227T093000"],
            ["20261228T093000", "20261229T093000", "20261230T093000"],
            "Asia/Shanghai",
        ),
        (
            "DTSTART;VALUE=DATE:20261226",
            "20261228",
            "20261227",
            ["20261226", "20261227"],
            ["20261228", "20261229", "20261230"],
            "Asia/Shanghai",
        ),
    ],
)
def test_split_and_truncate_keep_instances(
    start: str,
    split_id: str,
    until: str,
    old_ids: list[str],
    new_ids: list[str],
    tzid: str,
) -> None:
    """两种写入路径都保留拆分点之前的实例，新系列从拆分点开始。"""
    raw = (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\n"
        f"UID:split-test\r\n{start}\r\nRRULE:FREQ=DAILY;COUNT=5\r\n"
        "SUMMARY:Test\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
    )
    split = split_this_and_future(
        raw, split_id, PartialFields(summary="new"), new_uid="new-test", default_tzid=tzid
    )
    truncated = truncate_this_and_future(raw, split_id, default_tzid=tzid)
    window_start = datetime(2026, 1, 1, tzinfo=ZoneInfo("UTC"))
    window_end = datetime(2027, 1, 1, tzinfo=ZoneInfo("UTC"))

    def occurrence_ids(value: bytes) -> list[str | None]:
        parsed = parse(value, default_tzid=tzid)
        return [
            item.recurrence_id
            for item in expand(
                parsed, window_start=window_start, window_end=window_end, default_tzid=tzid
            )
        ]

    for value in (split.old_raw, truncated):
        assert parse(value, default_tzid=tzid).rrule == f"FREQ=DAILY;UNTIL={until}"
        assert occurrence_ids(value) == old_ids
    assert occurrence_ids(split.new_raw) == new_ids
