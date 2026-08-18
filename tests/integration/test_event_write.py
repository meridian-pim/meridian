"""EventWriteService / TaskWriteService 走统一写入管线。"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import date

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.ids import new_rest_href
from meridian.db.models.collection import DavCollection
from meridian.db.models.resource import DavResource
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.events.schemas import EventFields, PartialEventFields, SplitResult
from meridian.domain.events.write import EventWriteService
from meridian.domain.resources.schemas import WriteMeta
from meridian.domain.resources.service import ResourceService
from meridian.domain.tasks.schemas import TaskFields
from meridian.domain.tasks.write import TaskWriteService
from meridian.domain.users.service import UserService
from meridian.formats.ical.parse import parse
from tests.conftest import TEST_USER_TZID

pytestmark = pytest.mark.integration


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


def _rest_meta(user_id: int, if_match: str | None = None) -> WriteMeta:
    return WriteMeta(source="rest", actor_id=user_id, if_match=if_match)


async def test_create_event_put_then_parse_raw(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, calendar = await _user_and_calendar(db_session, runtime_settings)
    writer = EventWriteService(runtime_settings)
    result = await writer.create(
        db_session,
        user_id,
        calendar.id,
        EventFields(summary="REST 事件 #study", dtstart=date(2026, 8, 17), time_type="date"),
        _rest_meta(user_id),
    )
    assert result.created
    assert result.component_type == "VEVENT"
    assert result.uid is not None
    resource = await db_session.get(DavResource, result.resource_id)
    assert resource is not None
    parsed = parse(resource.raw_data, default_tzid=TEST_USER_TZID)
    assert parsed.summary == "REST 事件"
    assert parsed.categories == ["study"]
    assert parsed.master.get("DTEND") is not None
    assert parsed.master.get("DTEND").value == "20260818"  # type: ignore[union-attr]
    assert parsed.tree.text("PRODID") == "-//Meridian//REST//EN"


async def test_patch_apple_fixture_keeps_x_props(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    ics_fixture: Callable[[str], bytes],
) -> None:
    user_id, calendar = await _user_and_calendar(db_session, runtime_settings)
    resources = ResourceService(runtime_settings)
    apple = ics_fixture("apple-event-rrule-alarm.ics")
    put = await resources.put(
        db_session,
        collection_id=calendar.id,
        href=new_rest_href(),
        raw_data=apple,
        meta=_rest_meta(user_id),
    )
    writer = EventWriteService(runtime_settings)
    updated = await writer.update(
        db_session,
        user_id,
        put.resource_id,
        PartialEventFields(summary="patched"),
        _rest_meta(user_id, if_match=put.etag),
        scope="all",
    )
    assert not isinstance(updated, SplitResult)
    resource = await db_session.get(DavResource, put.resource_id)
    assert resource is not None
    parsed = parse(resource.raw_data, default_tzid=TEST_USER_TZID)
    assert parsed.summary == "patched"
    assert "X-APPLE-TRAVEL-ADVISORY-BEHAVIOR" in parsed.x_prop_names
    assert parsed.has_alarms
    assert any(child.name == "VALARM" for child in parsed.master.components)


async def test_complete_task(db_session: AsyncSession, runtime_settings: RuntimeSettings) -> None:
    user_id, calendar = await _user_and_calendar(db_session, runtime_settings)
    writer = TaskWriteService(runtime_settings)
    created = await writer.create(
        db_session,
        user_id,
        calendar.id,
        TaskFields(summary="写作业", status="NEEDS-ACTION", percent_complete=0),
        _rest_meta(user_id),
    )
    done = await writer.complete(
        db_session,
        user_id,
        created.resource_id,
        _rest_meta(user_id, if_match=created.etag),
    )
    assert not isinstance(done, SplitResult)
    resource = await db_session.get(DavResource, created.resource_id)
    assert resource is not None
    parsed = parse(resource.raw_data, default_tzid=TEST_USER_TZID)
    assert parsed.status == "COMPLETED"
    assert parsed.percent_complete == 100
    assert parsed.completed_utc is not None
    assert parsed.master.get("COMPLETED") is not None
    assert parsed.master.get("COMPLETED").value.endswith("Z")  # type: ignore[union-attr]
