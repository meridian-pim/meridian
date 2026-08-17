"""重复展开投影、窗口外实时展开、GiST 相交查询。"""

from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import FrozenClock
from meridian.core.errors import InvalidPayloadError
from meridian.core.ids import new_href
from meridian.db.models.calendar_index import CalendarIndex, CalendarOccurrence
from meridian.db.models.collection import DavCollection
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.resources.service import ResourceService
from meridian.domain.users.service import UserService
from tests.conftest import TEST_USER_TZID

pytestmark = pytest.mark.integration

_CANCELLED_OVERRIDE = b"""BEGIN:VCALENDAR
CALSCALE:GREGORIAN
PRODID:-//Apple Inc.//macOS 15.5 EKEvent 4325//EN
VERSION:2.0
BEGIN:VTIMEZONE
TZID:Asia/Shanghai
BEGIN:STANDARD
TZOFFSETFROM:+0800
TZOFFSETTO:+0800
DTSTART:19700101T000000
TZNAME:CST
END:STANDARD
END:VTIMEZONE
BEGIN:VEVENT
UID:apple-override-exdate@meridian.test
DTSTART;TZID=Asia/Shanghai:20260817T090000
DTEND;TZID=Asia/Shanghai:20260817T100000
SUMMARY:Weekly studio
RRULE:FREQ=WEEKLY;COUNT=8
EXDATE;TZID=Asia/Shanghai:20260824T090000
DTSTAMP:20260817T024500Z
SEQUENCE:0
END:VEVENT
BEGIN:VEVENT
UID:apple-override-exdate@meridian.test
RECURRENCE-ID;TZID=Asia/Shanghai:20260831T090000
DTSTART;TZID=Asia/Shanghai:20260831T140000
DTEND;TZID=Asia/Shanghai:20260831T150000
SUMMARY:Weekly studio (moved)
DTSTAMP:20260817T024500Z
SEQUENCE:1
END:VEVENT
BEGIN:VEVENT
UID:apple-override-exdate@meridian.test
RECURRENCE-ID;TZID=Asia/Shanghai:20260907T090000
DTSTART;TZID=Asia/Shanghai:20260907T090000
DTEND;TZID=Asia/Shanghai:20260907T100000
STATUS:CANCELLED
SUMMARY:Weekly studio
DTSTAMP:20260817T024500Z
SEQUENCE:1
END:VEVENT
END:VCALENDAR
"""

_OVERRIDE_LEFT_WINDOW = b"""BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:moved-out@meridian.test
DTSTART;TZID=Asia/Shanghai:20260817T090000
DTEND;TZID=Asia/Shanghai:20260817T100000
RRULE:FREQ=WEEKLY;COUNT=4
SUMMARY:leave-window
END:VEVENT
BEGIN:VEVENT
UID:moved-out@meridian.test
RECURRENCE-ID;TZID=Asia/Shanghai:20260817T090000
DTSTART;TZID=Asia/Shanghai:20300817T090000
DTEND;TZID=Asia/Shanghai:20300817T100000
SUMMARY:far future
END:VEVENT
END:VCALENDAR
"""

_INFINITE_DAILY = b"""BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:infinite-daily@meridian.test
DTSTART:20260817T090000Z
DTEND:20260817T100000Z
RRULE:FREQ=DAILY
SUMMARY:forever
END:VEVENT
END:VCALENDAR
"""

_FLOATING = b"""BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:floating-sh@meridian.test
DTSTART:20260817T090000
DTEND:20260817T100000
SUMMARY:floating
END:VEVENT
END:VCALENDAR
"""

_ZERO_LENGTH = b"""BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:zero-length@meridian.test
DTSTART:20260817T010000Z
DTEND:20260817T010000Z
SUMMARY:instant
END:VEVENT
END:VCALENDAR
"""

_CAP = b"""BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:cap-minutely@meridian.test
DTSTART:20260817T000000Z
RRULE:FREQ=MINUTELY;COUNT=20000
SUMMARY:cap
END:VEVENT
END:VCALENDAR
"""


async def _user_and_calendar(
    session: AsyncSession, runtime: RuntimeSettings
) -> tuple[int, DavCollection]:
    name = f"u-{uuid.uuid4().hex[:12]}"
    user = await UserService().create_user(
        session, username=name, password="pw", tzid=TEST_USER_TZID, runtime=runtime
    )
    calendar = await session.scalar(
        select(DavCollection).where(
            DavCollection.user_id == user.id,
            DavCollection.slug == "calendar",
            DavCollection.deleted_at.is_(None),
        )
    )
    assert calendar is not None
    return user.id, calendar


async def _rows_for(session: AsyncSession, resource_id: int) -> list[CalendarOccurrence]:
    return list(
        (
            await session.scalars(
                select(CalendarOccurrence)
                .where(CalendarOccurrence.resource_id == resource_id)
                .order_by(CalendarOccurrence.instance_start)
            )
        ).all()
    )


async def test_override_exdate_cancelled_projection(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    frozen_clock: FrozenClock,
) -> None:
    _user_id, calendar = await _user_and_calendar(db_session, runtime_settings)
    service = ResourceService(runtime_settings, frozen_clock)
    created = await service.put(
        db_session,
        collection_id=calendar.id,
        href=new_href(),
        raw_data=_CANCELLED_OVERRIDE,
    )
    rows = await _rows_for(db_session, created.resource_id)
    by_local = {row.instance_start_local.date().isoformat(): row for row in rows}
    assert "2026-08-24" not in by_local
    moved = by_local["2026-08-31"]
    assert moved.is_exception is True
    assert moved.instance_start_local.hour == 14
    assert moved.is_cancelled is False
    cancelled = by_local["2026-09-07"]
    assert cancelled.is_cancelled is True
    assert cancelled.is_exception is True
    for day in ("2026-08-17", "2026-09-14", "2026-09-21", "2026-09-28", "2026-10-05"):
        assert day in by_local
        assert by_local[day].is_exception is False

    start = datetime(2026, 8, 1, tzinfo=ZoneInfo("UTC"))
    end = datetime(2026, 11, 1, tzinfo=ZoneInfo("UTC"))
    visible = await service.events.list_occurrences(
        db_session, [calendar.id], start, end, default_tzid="Asia/Shanghai"
    )
    visible_days = {row.instance_start_local.date().isoformat() for row in visible}
    assert "2026-09-07" not in visible_days
    assert "2026-08-24" not in visible_days
    with_cancelled = await service.events.list_occurrences(
        db_session,
        [calendar.id],
        start,
        end,
        default_tzid="Asia/Shanghai",
        include_cancelled=True,
    )
    cancelled_days = {row.instance_start_local.date().isoformat() for row in with_cancelled}
    assert "2026-09-07" in cancelled_days


async def test_override_moved_outside_window_drops_master_seed(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    frozen_clock: FrozenClock,
) -> None:
    _user_id, calendar = await _user_and_calendar(db_session, runtime_settings)
    service = ResourceService(runtime_settings, frozen_clock)
    created = await service.put(
        db_session,
        collection_id=calendar.id,
        href=new_href(),
        raw_data=_OVERRIDE_LEFT_WINDOW,
    )
    rows = await _rows_for(db_session, created.resource_id)
    days = {row.instance_start_local.date().isoformat() for row in rows}
    assert "2026-08-17" not in days
    assert "2030-08-17" not in days
    assert {"2026-08-24", "2026-08-31", "2026-09-07"} <= days
    assert all(not row.is_exception for row in rows)


async def test_infinite_rrule_live_expands_outside_window(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    frozen_clock: FrozenClock,
) -> None:
    narrow = replace(
        runtime_settings,
        occurrence=replace(runtime_settings.occurrence, past_window_days=1, future_window_days=1),
    )
    _user_id, calendar = await _user_and_calendar(db_session, narrow)
    service = ResourceService(narrow, frozen_clock)
    created = await service.put(
        db_session,
        collection_id=calendar.id,
        href=new_href(),
        raw_data=_INFINITE_DAILY,
    )
    idx = await db_session.get(CalendarIndex, created.resource_id)
    assert idx is not None
    assert idx.recurrence_until is None
    stored = await _rows_for(db_session, created.resource_id)
    assert stored
    assert all(row.instance_start.year == 2026 for row in stored)

    start = datetime(2027, 8, 17, tzinfo=ZoneInfo("UTC"))
    end = datetime(2027, 8, 20, tzinfo=ZoneInfo("UTC"))
    rows = await service.events.list_occurrences(
        db_session, [calendar.id], start, end, default_tzid="Asia/Shanghai"
    )
    assert [row.instance_start.date().isoformat() for row in rows] == [
        "2027-08-17",
        "2027-08-18",
        "2027-08-19",
    ]


async def test_floating_matches_shanghai_interpreted_utc_range(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    frozen_clock: FrozenClock,
) -> None:
    _user_id, calendar = await _user_and_calendar(db_session, runtime_settings)
    service = ResourceService(runtime_settings, frozen_clock)
    created = await service.put(
        db_session, collection_id=calendar.id, href=new_href(), raw_data=_FLOATING
    )
    idx = await db_session.get(CalendarIndex, created.resource_id)
    assert idx is not None
    assert idx.dtstart_utc == datetime(2026, 8, 17, 1, 0, tzinfo=ZoneInfo("UTC"))
    rows = await service.events.list_occurrences(
        db_session,
        [calendar.id],
        datetime(2026, 8, 17, 1, 0, tzinfo=ZoneInfo("UTC")),
        datetime(2026, 8, 17, 2, 0, tzinfo=ZoneInfo("UTC")),
        default_tzid="Asia/Shanghai",
    )
    assert len(rows) == 1
    assert rows[0].resource_id == created.resource_id


async def test_zero_length_occurrence_overlaps_half_open_range(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    frozen_clock: FrozenClock,
) -> None:
    _user_id, calendar = await _user_and_calendar(db_session, runtime_settings)
    service = ResourceService(runtime_settings, frozen_clock)
    created = await service.put(
        db_session, collection_id=calendar.id, href=new_href(), raw_data=_ZERO_LENGTH
    )
    rows = await service.events.list_occurrences(
        db_session,
        [calendar.id],
        datetime(2026, 8, 17, 0, 30, tzinfo=ZoneInfo("UTC")),
        datetime(2026, 8, 17, 2, 0, tzinfo=ZoneInfo("UTC")),
        default_tzid="UTC",
    )
    assert len(rows) == 1
    assert rows[0].resource_id == created.resource_id
    assert rows[0].instance_start == rows[0].instance_end


async def test_expand_cap_does_not_fill_occurrences(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    frozen_clock: FrozenClock,
) -> None:
    _user_id, calendar = await _user_and_calendar(db_session, runtime_settings)
    service = ResourceService(runtime_settings, frozen_clock)
    href = new_href()
    with pytest.raises(InvalidPayloadError, match="10000"):
        await service.put(db_session, collection_id=calendar.id, href=href, raw_data=_CAP)
    occ = list(
        (
            await db_session.scalars(
                select(CalendarOccurrence).where(CalendarOccurrence.collection_id == calendar.id)
            )
        ).all()
    )
    assert occ == []
