"""搜索性能：1 万事件 + 2 千联系人下 P95 < 200 ms。

默认跳过。运行：``MERIDIAN_SEARCH_PERF=1 uv run pytest tests/integration/test_search_perf.py -m slow``
"""

from __future__ import annotations

import os
import time
import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.ids import new_href
from meridian.db.models.collection import DavCollection
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.resources.schemas import WriteMeta
from meridian.domain.resources.service import ResourceService
from meridian.domain.search.service import SearchService
from meridian.domain.users.service import UserService
from tests.conftest import TEST_USER_TZID

pytestmark = [pytest.mark.integration, pytest.mark.slow]

_EVENT_N = 10_000
_CONTACT_N = 2_000
_ROUNDS = 20
_P95_SECONDS = 0.2


def _event(uid: str, summary: str, start: str) -> bytes:
    return f"""BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:{uid}
DTSTART;TZID={TEST_USER_TZID}:{start}
DTEND;TZID={TEST_USER_TZID}:20260907T100000
SUMMARY:{summary}
CATEGORIES:exam
END:VEVENT
END:VCALENDAR
""".encode()


def _vcard(uid: str, fn: str) -> bytes:
    return f"""BEGIN:VCARD
VERSION:3.0
UID:{uid}
FN:{fn}
N:{fn};;;;
TEL;TYPE=CELL:+1555{uid[-7:]}
END:VCARD
""".encode()


@pytest.mark.skipif(
    not os.environ.get("MERIDIAN_SEARCH_PERF"),
    reason="set MERIDIAN_SEARCH_PERF=1 to run the 10k-row search P95 test",
)
async def test_search_p95_under_200ms(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    name = f"perf-{uuid.uuid4().hex[:12]}"
    user = await UserService().create_user(
        db_session, username=name, password="pw", tzid=TEST_USER_TZID, runtime=runtime_settings
    )
    calendar = await db_session.scalar(
        select(DavCollection).where(
            DavCollection.user_id == user.id,
            DavCollection.slug == "calendar",
            DavCollection.deleted_at.is_(None),
        )
    )
    contacts = await db_session.scalar(
        select(DavCollection).where(
            DavCollection.user_id == user.id,
            DavCollection.slug == "contacts",
            DavCollection.deleted_at.is_(None),
        )
    )
    assert calendar is not None
    assert contacts is not None
    resources = ResourceService(runtime_settings)
    meta = WriteMeta(actor_id=user.id, source="rest")
    for index in range(_EVENT_N):
        summary = "考试" if index % 50 == 0 else f"event {index}"
        await resources.put(
            db_session,
            collection_id=calendar.id,
            href=new_href(),
            raw_data=_event(f"perf-event-{index}@t", summary, "20260907T090000"),
            meta=meta,
        )
    for index in range(_CONTACT_N):
        await resources.put(
            db_session,
            collection_id=contacts.id,
            href=new_href(addressbook=True),
            raw_data=_vcard(f"perf-contact-{index}@t", f"Person {index}"),
            meta=meta,
        )
    search = SearchService(runtime_settings)
    samples: list[float] = []
    for _ in range(_ROUNDS):
        started = time.perf_counter()
        result = await search.search(
            db_session,
            user.id,
            query="考试",
            kinds={"event"},
            start=None,
            end=None,
            calendars=None,
            addressbooks=None,
            tags_any=["exam"],
            tags_all=None,
            tags_not=None,
            status=None,
            priority=None,
            source=None,
            limit=20,
            cursor=None,
        )
        samples.append(time.perf_counter() - started)
        assert result.events
    samples.sort()
    p95 = samples[max(0, int(0.95 * len(samples)) - 1)]
    assert p95 < _P95_SECONDS, f"search P95 {p95:.3f}s >= {_P95_SECONDS}s; samples={samples}"
