"""occurrence 列表：投影列 JOIN，查询次数不随结果数增长。"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import date, datetime
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.api.schemas.events import EventOccurrenceOut
from meridian.api.v1._serializers import list_occurrence_page
from meridian.core.clock import FrozenClock
from meridian.db.models.collection import DavCollection
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.events.schemas import EventFields
from meridian.domain.events.service import EventService
from meridian.domain.events.write import EventWriteService
from meridian.domain.resources.schemas import WriteMeta
from meridian.domain.users.service import UserService
from tests.conftest import TEST_USER_TZID

pytestmark = pytest.mark.integration

_START = datetime(2026, 9, 7, tzinfo=ZoneInfo("Asia/Shanghai"))
_END = datetime(2026, 9, 8, tzinfo=ZoneInfo("Asia/Shanghai"))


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


async def _seed_events(
    session: AsyncSession,
    runtime: RuntimeSettings,
    clock: FrozenClock,
    user_id: int,
    calendar_id: int,
    count: int,
) -> None:
    writer = EventWriteService(runtime, clock)
    meta = WriteMeta(source="rest", actor_id=user_id)
    for index in range(count):
        await writer.create(
            session,
            user_id,
            calendar_id,
            EventFields(
                summary=f"Event {index}",
                dtstart=date(2026, 9, 7),
                time_type="date",
                location="Hall",
                reminder_minutes=10 if index % 2 == 0 else None,
            ),
            meta,
        )


def _listen_selects(session: AsyncSession) -> tuple[list[str], Any, Callable[..., Any]]:
    statements: list[str] = []
    engine = session.bind
    assert engine is not None
    sync_engine = engine.sync_engine

    def before_cursor_execute(
        conn: object,
        cursor: object,
        statement: str,
        parameters: object,
        context: object,
        executemany: bool,
    ) -> None:
        del conn, cursor, parameters, context, executemany
        lowered = statement.lstrip().lower()
        if not lowered.startswith("select"):
            return
        if "calendar_index" in lowered or "resource_tag" in lowered or "tags" in lowered:
            statements.append(statement)

    event.listen(sync_engine, "before_cursor_execute", before_cursor_execute)
    return statements, sync_engine, before_cursor_execute


async def test_occurrence_list_query_count_does_not_scale(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    frozen_clock: FrozenClock,
) -> None:
    user_id, calendar = await _user_and_calendar(db_session, runtime_settings)
    events = EventService(runtime_settings, frozen_clock)
    viewer = SimpleNamespace(id=user_id)

    async def page_after_adding(count: int) -> tuple[int, int]:
        await _seed_events(db_session, runtime_settings, frozen_clock, user_id, calendar.id, count)
        occurrences = await events.list_occurrences(
            db_session,
            [calendar.id],
            _START,
            _END,
            component_type="VEVENT",
            default_tzid=TEST_USER_TZID,
        )
        statements, target, listener = _listen_selects(db_session)
        try:
            page = await list_occurrence_page(
                db_session,
                viewer,
                occurrences,
                tags_any=None,
                tags_all=None,
                tags_not=None,
                q=None,
                status=None,
                limit=None,
                cursor=None,
                item_model=EventOccurrenceOut,
            )
        finally:
            event.remove(target, "before_cursor_execute", listener)
        assert len(page.items) >= count
        assert page.items[0].location == "Hall"
        assert page.items[0].has_alarms in {True, False}
        assert page.items[0].collection_name
        return len(statements), len(page.items)

    small_queries, small_items = await page_after_adding(8)
    large_queries, large_items = await page_after_adding(16)
    assert large_items > small_items
    assert large_queries == small_queries
    assert large_queries < large_items
    assert small_queries <= 4
