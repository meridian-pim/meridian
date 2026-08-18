"""统一 Search Service：关键词、标签、时间范围、电话后缀。"""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import FrozenClock
from meridian.core.ids import new_href
from meridian.db.models.collection import DavCollection
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.resources.schemas import WriteMeta
from meridian.domain.resources.service import ResourceService
from meridian.domain.search.schemas import SearchResult
from meridian.domain.search.service import SearchService
from meridian.domain.users.service import UserService
from tests.conftest import TEST_USER_TZID

pytestmark = pytest.mark.integration

_TZ = ZoneInfo(TEST_USER_TZID)
_SEQ_SCAN = re.compile(
    r"(?:Parallel )?Seq Scan on (calendar_index|contact_index|calendar_occurrences)\b"
)


def _event_ics(
    uid: str,
    *,
    summary: str,
    start: str,
    end: str,
    categories: str | None = None,
    rrule: str | None = None,
) -> bytes:
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "BEGIN:VEVENT",
        f"UID:{uid}",
        f"DTSTART;TZID={TEST_USER_TZID}:{start}",
        f"DTEND;TZID={TEST_USER_TZID}:{end}",
        f"SUMMARY:{summary}",
    ]
    if categories:
        lines.append(f"CATEGORIES:{categories}")
    if rrule:
        lines.append(f"RRULE:{rrule}")
    lines.extend(["END:VEVENT", "END:VCALENDAR", ""])
    return "\n".join(lines).encode()


def _vtodo_ics(uid: str, *, summary: str, categories: str | None = None) -> bytes:
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "BEGIN:VTODO",
        f"UID:{uid}",
        f"SUMMARY:{summary}",
        "STATUS:NEEDS-ACTION",
    ]
    if categories:
        lines.append(f"CATEGORIES:{categories}")
    lines.extend(["END:VTODO", "END:VCALENDAR", ""])
    return "\n".join(lines).encode()


def _vcard(
    uid: str,
    *,
    fn: str,
    n: str,
    tel: str | None = None,
    email: str | None = None,
    org: str | None = None,
    extra: str = "",
) -> bytes:
    lines = ["BEGIN:VCARD", "VERSION:3.0", f"UID:{uid}", f"FN:{fn}", f"N:{n}"]
    if org:
        lines.append(f"ORG:{org}")
    if email:
        lines.append(f"EMAIL;TYPE=INTERNET:{email}")
    if tel:
        lines.append(f"TEL;TYPE=CELL:{tel}")
    if extra:
        lines.extend(line for line in extra.splitlines() if line)
    lines.append("END:VCARD")
    return "\n".join(lines).encode()


async def _user_collections(
    session: AsyncSession, runtime: RuntimeSettings
) -> tuple[int, DavCollection, DavCollection]:
    user = await UserService().create_user(
        session,
        username=f"s-{uuid.uuid4().hex[:12]}",
        password="pw",
        tzid=TEST_USER_TZID,
        runtime=runtime,
    )
    calendar = await session.scalar(
        select(DavCollection).where(
            DavCollection.user_id == user.id,
            DavCollection.slug == "calendar",
            DavCollection.deleted_at.is_(None),
        )
    )
    contacts = await session.scalar(
        select(DavCollection).where(
            DavCollection.user_id == user.id,
            DavCollection.slug == "contacts",
            DavCollection.deleted_at.is_(None),
        )
    )
    assert calendar is not None
    assert contacts is not None
    return user.id, calendar, contacts


def _rest_meta() -> WriteMeta:
    return WriteMeta(source="rest")


async def _put(
    session: AsyncSession,
    runtime: RuntimeSettings,
    collection_id: int,
    raw: bytes,
    *,
    addressbook: bool = False,
    clock: FrozenClock | None = None,
) -> int:
    created = await ResourceService(runtime, clock).put(
        session,
        collection_id=collection_id,
        href=new_href(addressbook=addressbook),
        raw_data=raw,
        meta=_rest_meta(),
    )
    return created.resource_id


async def _search(
    service: SearchService,
    session: AsyncSession,
    user_id: int,
    *,
    query: str | None = None,
    kinds: set[str] | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    calendars: list[int] | None = None,
    addressbooks: list[int] | None = None,
    tags_any: list[str] | None = None,
    tags_all: list[str] | None = None,
    tags_not: list[str] | None = None,
    status: str | None = None,
    priority: int | None = None,
    source: str | None = None,
    limit: int = 50,
    cursor: dict[str, object] | None = None,
) -> SearchResult:
    return await service.search(
        session,
        user_id,
        query=query,
        kinds=kinds,
        start=start,
        end=end,
        calendars=calendars,
        addressbooks=addressbooks,
        tags_any=tags_any,
        tags_all=tags_all,
        tags_not=tags_not,
        status=status,
        priority=priority,
        source=source,
        limit=limit,
        cursor=cursor,
    )


async def test_keyword_hits_summary(
    db_session: AsyncSession, runtime_settings: RuntimeSettings, frozen_clock: FrozenClock
) -> None:
    user_id, calendar, _contacts = await _user_collections(db_session, runtime_settings)
    hit_id = await _put(
        db_session,
        runtime_settings,
        calendar.id,
        _event_ics(
            "amc@meridian.test",
            summary="AMC 数论练习",
            start="20260907T090000",
            end="20260907T100000",
        ),
        clock=frozen_clock,
    )
    await _put(
        db_session,
        runtime_settings,
        calendar.id,
        _event_ics(
            "other@meridian.test",
            summary="买菜",
            start="20260907T110000",
            end="20260907T120000",
        ),
        clock=frozen_clock,
    )
    service = SearchService(runtime_settings, frozen_clock)
    result = await _search(service, db_session, user_id, query="AMC", kinds={"event"})
    assert [hit.resource_id for hit in result.events] == [hit_id]
    assert result.events[0].summary == "AMC 数论练习"
    mixed = await _search(service, db_session, user_id, query="AMC")
    assert [hit.resource_id for hit in mixed.events] == [hit_id]
    assert mixed.contacts == []
    assert mixed.tasks == []


async def test_chinese_keyword_hits_via_trgm(
    db_session: AsyncSession, runtime_settings: RuntimeSettings, frozen_clock: FrozenClock
) -> None:
    user_id, calendar, _contacts = await _user_collections(db_session, runtime_settings)
    hit_id = await _put(
        db_session,
        runtime_settings,
        calendar.id,
        _event_ics(
            "exam-zh@meridian.test",
            summary="期中考试",
            start="20260820T090000",
            end="20260820T110000",
        ),
        clock=frozen_clock,
    )
    service = SearchService(runtime_settings, frozen_clock)
    result = await _search(service, db_session, user_id, query="考试", kinds={"event"})
    assert [hit.resource_id for hit in result.events] == [hit_id]


async def test_time_range_tag_and_keyword_combo(
    db_session: AsyncSession, runtime_settings: RuntimeSettings, frozen_clock: FrozenClock
) -> None:
    user_id, calendar, _contacts = await _user_collections(db_session, runtime_settings)
    hit_id = await _put(
        db_session,
        runtime_settings,
        calendar.id,
        _event_ics(
            "next-week-exam@meridian.test",
            summary="下周期中考试",
            start="20260824T090000",
            end="20260824T110000",
            categories="exam",
        ),
        clock=frozen_clock,
    )
    await _put(
        db_session,
        runtime_settings,
        calendar.id,
        _event_ics(
            "this-week-exam@meridian.test",
            summary="本周期中考试",
            start="20260817T090000",
            end="20260817T110000",
            categories="exam",
        ),
        clock=frozen_clock,
    )
    await _put(
        db_session,
        runtime_settings,
        calendar.id,
        _event_ics(
            "next-week-other@meridian.test",
            summary="下周开会",
            start="20260825T090000",
            end="20260825T100000",
            categories="work",
        ),
        clock=frozen_clock,
    )
    start = datetime(2026, 8, 24, tzinfo=_TZ)
    end = datetime(2026, 8, 31, tzinfo=_TZ)
    service = SearchService(runtime_settings, frozen_clock)
    result = await _search(
        service,
        db_session,
        user_id,
        query="考试",
        kinds={"event"},
        start=start,
        end=end,
        tags_any=["exam"],
    )
    assert [hit.resource_id for hit in result.events] == [hit_id]
    assert result.events[0].instance_start is not None


async def test_phone_last_eight_digits_hit_contact(
    db_session: AsyncSession, runtime_settings: RuntimeSettings, frozen_clock: FrozenClock
) -> None:
    user_id, _calendar, contacts = await _user_collections(db_session, runtime_settings)
    hit_id = await _put(
        db_session,
        runtime_settings,
        contacts.id,
        _vcard(
            "ada@meridian.test",
            fn="Ada Lovelace",
            n="Lovelace;Ada;;;",
            tel="+1-555-010-87654321",
            email="ada@example.test",
        ),
        addressbook=True,
        clock=frozen_clock,
    )
    await _put(
        db_session,
        runtime_settings,
        contacts.id,
        _vcard(
            "charles@meridian.test",
            fn="Charles Babbage",
            n="Babbage;Charles;;;",
            tel="+44 20 7946 0958",
        ),
        addressbook=True,
        clock=frozen_clock,
    )
    service = SearchService(runtime_settings, frozen_clock)
    result = await _search(service, db_session, user_id, query="87654321", kinds={"contact"})
    assert [hit.resource_id for hit in result.contacts] == [hit_id]


async def test_tags_all_and_tags_not(
    db_session: AsyncSession, runtime_settings: RuntimeSettings, frozen_clock: FrozenClock
) -> None:
    user_id, calendar, _contacts = await _user_collections(db_session, runtime_settings)
    both_id = await _put(
        db_session,
        runtime_settings,
        calendar.id,
        _event_ics(
            "both@meridian.test",
            summary="双标签",
            start="20260901T090000",
            end="20260901T100000",
            categories="exam,STUDY",
        ),
        clock=frozen_clock,
    )
    exam_only = await _put(
        db_session,
        runtime_settings,
        calendar.id,
        _event_ics(
            "exam-only@meridian.test",
            summary="单标签考试",
            start="20260901T110000",
            end="20260901T120000",
            categories="exam",
        ),
        clock=frozen_clock,
    )
    home_id = await _put(
        db_session,
        runtime_settings,
        calendar.id,
        _event_ics(
            "home@meridian.test",
            summary="家务",
            start="20260901T130000",
            end="20260901T140000",
            categories="home",
        ),
        clock=frozen_clock,
    )
    service = SearchService(runtime_settings, frozen_clock)
    all_tags = await _search(
        service, db_session, user_id, kinds={"event"}, tags_all=["exam", "study"]
    )
    assert [hit.resource_id for hit in all_tags.events] == [both_id]
    not_exam = await _search(service, db_session, user_id, kinds={"event"}, tags_not=["exam"])
    assert {hit.resource_id for hit in not_exam.events} == {home_id}
    any_exam = await _search(service, db_session, user_id, kinds={"event"}, tags_any=["EXAM"])
    assert {hit.resource_id for hit in any_exam.events} == {both_id, exam_only}


async def test_recurring_event_only_occurrences_in_window(
    db_session: AsyncSession, runtime_settings: RuntimeSettings, frozen_clock: FrozenClock
) -> None:
    user_id, calendar, _contacts = await _user_collections(db_session, runtime_settings)
    resource_id = await _put(
        db_session,
        runtime_settings,
        calendar.id,
        _event_ics(
            "weekly@meridian.test",
            summary="周会",
            start="20260817T090000",
            end="20260817T100000",
            rrule="FREQ=WEEKLY;COUNT=6",
        ),
        clock=frozen_clock,
    )
    service = SearchService(runtime_settings, frozen_clock)
    in_window = await _search(
        service,
        db_session,
        user_id,
        kinds={"event"},
        start=datetime(2026, 8, 24, tzinfo=_TZ),
        end=datetime(2026, 8, 25, tzinfo=_TZ),
    )
    assert [hit.resource_id for hit in in_window.events] == [resource_id]
    instance = in_window.events[0].instance_start
    assert instance is not None
    assert instance.astimezone(_TZ).date().isoformat() == "2026-08-24"
    gap = await _search(
        service,
        db_session,
        user_id,
        kinds={"event"},
        start=datetime(2026, 8, 18, tzinfo=_TZ),
        end=datetime(2026, 8, 19, tzinfo=_TZ),
    )
    assert gap.events == []


async def test_does_not_return_other_user_data(
    db_session: AsyncSession, runtime_settings: RuntimeSettings, frozen_clock: FrozenClock
) -> None:
    user_a, calendar_a, _c_a = await _user_collections(db_session, runtime_settings)
    _user_b, calendar_b, _c_b = await _user_collections(db_session, runtime_settings)
    mine = await _put(
        db_session,
        runtime_settings,
        calendar_a.id,
        _event_ics(
            "mine@meridian.test",
            summary="我的考试",
            start="20260824T090000",
            end="20260824T100000",
        ),
        clock=frozen_clock,
    )
    await _put(
        db_session,
        runtime_settings,
        calendar_b.id,
        _event_ics(
            "theirs@meridian.test",
            summary="别人的考试",
            start="20260824T090000",
            end="20260824T100000",
        ),
        clock=frozen_clock,
    )
    service = SearchService(runtime_settings, frozen_clock)
    result = await _search(service, db_session, user_a, query="考试", kinds={"event"})
    assert [hit.resource_id for hit in result.events] == [mine]


async def test_explain_uses_indexes(
    db_session: AsyncSession, runtime_settings: RuntimeSettings, frozen_clock: FrozenClock
) -> None:
    user_id, calendar, contacts = await _user_collections(db_session, runtime_settings)
    await _put(
        db_session,
        runtime_settings,
        calendar.id,
        _event_ics(
            "plan-exam@meridian.test",
            summary="下周考试",
            start="20260824T090000",
            end="20260824T110000",
            categories="exam",
        ),
        clock=frozen_clock,
    )
    await _put(
        db_session,
        runtime_settings,
        contacts.id,
        _vcard(
            "plan-ada@meridian.test",
            fn="Ada Lovelace",
            n="Lovelace;Ada;;;",
            tel="+1-555-010-87654321",
        ),
        addressbook=True,
        clock=frozen_clock,
    )
    service = SearchService(runtime_settings, frozen_clock)
    await db_session.execute(text("SET LOCAL enable_seqscan = off"))
    start = datetime(2026, 8, 24, tzinfo=_TZ)
    end = datetime(2026, 8, 31, tzinfo=_TZ)
    calendar_plan = await service.explain(
        db_session,
        user_id,
        target="event",
        query="考试",
        kinds={"event"},
        start=start,
        end=end,
        calendars=None,
        addressbooks=None,
        tags_any=["exam"],
        tags_all=None,
        tags_not=None,
        status=None,
        priority=None,
        source=None,
        limit=50,
        cursor=None,
    )
    contact_plan = await service.explain(
        db_session,
        user_id,
        target="contact",
        query="87654321",
        kinds={"contact"},
        start=None,
        end=None,
        calendars=None,
        addressbooks=None,
        tags_any=None,
        tags_all=None,
        tags_not=None,
        status=None,
        priority=None,
        source=None,
        limit=50,
        cursor=None,
    )
    assert _SEQ_SCAN.search(calendar_plan) is None, calendar_plan
    assert _SEQ_SCAN.search(contact_plan) is None, contact_plan
    assert "calendar_occurrences" in calendar_plan
    assert "ix_calendar_occurrences_overlap" in calendar_plan or "instance_range" in calendar_plan
    assert (
        "ix_calendar_index_search" in calendar_plan
        or "ix_calendar_index_summary" in calendar_plan
        or "search_vector" in calendar_plan
        or "summary" in calendar_plan
    )
    assert (
        "ix_contact_index_search" in contact_plan
        or "ix_contact_index_name" in contact_plan
        or "ix_contact_phones_digits" in contact_plan
        or "search_vector" in contact_plan
        or "value_digits" in contact_plan
    )


async def test_undated_task_matches_time_range(
    db_session: AsyncSession, runtime_settings: RuntimeSettings, frozen_clock: FrozenClock
) -> None:
    user_id, calendar, _contacts = await _user_collections(db_session, runtime_settings)
    task_id = await _put(
        db_session,
        runtime_settings,
        calendar.id,
        _vtodo_ics("undated@meridian.test", summary="随时可做的考试复习", categories="exam"),
        clock=frozen_clock,
    )
    service = SearchService(runtime_settings, frozen_clock)
    result = await _search(
        service,
        db_session,
        user_id,
        query="考试",
        kinds={"task"},
        start=datetime(2026, 8, 24, tzinfo=_TZ),
        end=datetime(2026, 8, 31, tzinfo=_TZ),
        tags_any=["exam"],
    )
    assert [hit.resource_id for hit in result.tasks] == [task_id]
