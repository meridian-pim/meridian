"""插件宿主 SDK：只读日历 put、可写通讯录、工时 CRUD。"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.errors import NotFoundError, ReadOnlyCollectionError
from meridian.db.models.resource import DavResource
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.contacts.schemas import ContactFields
from meridian.domain.events.schemas import EventFields, PartialEventFields
from meridian.domain.tasks.schemas import PartialTaskFields, TaskFields
from meridian.domain.users.service import UserService
from meridian.formats.ical.parse import parse
from meridian.plugins.sdk import PluginHost
from tests.conftest import TEST_USER_TZID

pytestmark = pytest.mark.integration


async def _user_id(session: AsyncSession, runtime: RuntimeSettings) -> int:
    name = f"u-{uuid.uuid4().hex[:12]}"
    user = await UserService().create_user(
        session, username=name, password="pw", tzid=TEST_USER_TZID, runtime=runtime
    )
    return user.id


async def test_sdk_generated_calendar_put_and_reject_writable(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id = await _user_id(db_session, runtime_settings)
    host = PluginHost("syncdemo", runtime_settings)

    calendar = await host.collections.create(
        db_session,
        user_id,
        name="Plugin Cal",
        kind="calendar",
        writable=False,
    )
    assert calendar.source_type == "generated"
    assert calendar.slug.startswith("plugin-syncdemo-")
    with pytest.raises(ReadOnlyCollectionError):
        host.collections.require_writable(calendar)

    fields = EventFields(summary="Plugin event", dtstart=date(2026, 8, 17), time_type="date")
    with pytest.raises(ReadOnlyCollectionError):
        await host.events.create(db_session, user_id, calendar.id, fields, as_writable=True)

    created = await host.events.create(db_session, user_id, calendar.id, fields)
    assert created.created
    assert created.component_type == "VEVENT"
    resource = await host.events.get(db_session, user_id, created.resource_id)
    parsed = parse(resource.raw_data, default_tzid=TEST_USER_TZID)
    assert parsed.summary == "Plugin event"

    patched = await host.events.update(
        db_session,
        user_id,
        created.resource_id,
        PartialEventFields(summary="Plugin event 2"),
    )
    assert patched.resource_id == created.resource_id
    updated = await host.events.get(db_session, user_id, created.resource_id)
    assert parse(updated.raw_data, default_tzid=TEST_USER_TZID).summary == "Plugin event 2"

    seq = await host.events.delete(db_session, user_id, created.resource_id)
    assert seq >= 0

    deleted = await host.collections.delete(db_session, user_id, calendar.id)
    assert deleted.deleted_at is not None


async def test_sdk_writable_addressbook_and_time_records(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id = await _user_id(db_session, runtime_settings)
    host = PluginHost("syncdemo", runtime_settings)

    book = await host.collections.create(
        db_session,
        user_id,
        name="Plugin Book",
        kind="addressbook",
        writable=True,
    )
    assert book.source_type == "local"
    host.collections.require_writable(book)

    created = await host.contacts.create(
        db_session, user_id, book.id, ContactFields(fn="Ada Lovelace")
    )
    assert created.created
    contact = await host.contacts.get(db_session, user_id, created.resource_id)
    assert contact.component_type == "VCARD"

    row = await host.time_records.create(
        db_session,
        user_id,
        description="coding",
        started_at=datetime(2026, 9, 7, 9, 0, tzinfo=ZoneInfo("Asia/Shanghai")),
    )
    changed = await host.time_records.update(db_session, user_id, row.id, description="coding #x")
    assert changed.description == "coding #x"
    await host.time_records.delete(db_session, user_id, row.id)


async def test_sdk_generated_calendar_task_put_and_reject_writable(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id = await _user_id(db_session, runtime_settings)
    host = PluginHost("syncdemo", runtime_settings)

    calendar = await host.collections.create(
        db_session,
        user_id,
        name="Plugin Task Cal",
        kind="calendar",
        writable=False,
    )
    assert calendar.source_type == "generated"

    fields = TaskFields(summary="Plugin task", due=date(2026, 8, 17))
    with pytest.raises(ReadOnlyCollectionError):
        await host.tasks.create(db_session, user_id, calendar.id, fields, as_writable=True)

    created = await host.tasks.create(db_session, user_id, calendar.id, fields)
    assert created.created
    assert created.component_type == "VTODO"
    resource = await host.tasks.get(db_session, user_id, created.resource_id)
    parsed = parse(resource.raw_data, default_tzid=TEST_USER_TZID)
    assert parsed.summary == "Plugin task"

    patched = await host.tasks.update(
        db_session,
        user_id,
        created.resource_id,
        PartialTaskFields(summary="Plugin task 2"),
    )
    assert patched.resource_id == created.resource_id
    updated = await host.tasks.get(db_session, user_id, created.resource_id)
    assert parse(updated.raw_data, default_tzid=TEST_USER_TZID).summary == "Plugin task 2"

    seq = await host.tasks.delete(db_session, user_id, created.resource_id)
    assert seq >= 0


async def test_sdk_writable_calendar_task_crud(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id = await _user_id(db_session, runtime_settings)
    host = PluginHost("syncdemo", runtime_settings)

    calendar = await host.collections.create(
        db_session,
        user_id,
        name="Plugin Writable Task Cal",
        kind="calendar",
        writable=True,
    )
    assert calendar.source_type == "local"
    host.collections.require_writable(calendar)

    fields = TaskFields(summary="Local plugin task", due=date(2026, 9, 1))
    created = await host.tasks.create(db_session, user_id, calendar.id, fields)
    assert created.created
    assert created.component_type == "VTODO"
    resource = await host.tasks.get(db_session, user_id, created.resource_id)
    parsed = parse(resource.raw_data, default_tzid=TEST_USER_TZID)
    assert parsed.summary == "Local plugin task"

    patched = await host.tasks.update(
        db_session,
        user_id,
        created.resource_id,
        PartialTaskFields(summary="Local plugin task 2"),
    )
    assert patched.resource_id == created.resource_id
    updated = await host.tasks.get(db_session, user_id, created.resource_id)
    assert parse(updated.raw_data, default_tzid=TEST_USER_TZID).summary == "Local plugin task 2"

    seq = await host.tasks.delete(db_session, user_id, created.resource_id)
    assert seq >= 0


async def test_sdk_generated_calendar_put_by_uid_and_update(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id = await _user_id(db_session, runtime_settings)
    host = PluginHost("syncdemo", runtime_settings)

    calendar = await host.collections.create(
        db_session,
        user_id,
        name="Plugin UID Cal",
        kind="calendar",
        writable=False,
    )

    event_fields = EventFields(summary="Stable event", dtstart=date(2026, 8, 17), time_type="date")
    event = await host.events.create(
        db_session, user_id, calendar.id, event_fields, uid="stable-evt-1"
    )
    assert event.created
    by_uid = await host.resources.get_owned_by_uid(db_session, user_id, "stable-evt-1")
    assert by_uid.id == event.resource_id
    assert by_uid.component_type == "VEVENT"

    patched_event = await host.events.update(
        db_session,
        user_id,
        event.resource_id,
        PartialEventFields(summary="Stable event updated"),
    )
    assert patched_event.resource_id == event.resource_id
    updated_event = await host.resources.get_owned_by_uid(db_session, user_id, "stable-evt-1")
    updated_event_parsed = parse(updated_event.raw_data, default_tzid=TEST_USER_TZID)
    assert updated_event_parsed.summary == "Stable event updated"

    task_fields = TaskFields(summary="Stable task", due=date(2026, 8, 18))
    task = await host.tasks.create(
        db_session, user_id, calendar.id, task_fields, uid="stable-todo-1"
    )
    assert task.created
    by_uid_task = await host.resources.get_owned_by_uid(db_session, user_id, "stable-todo-1")
    assert by_uid_task.id == task.resource_id
    assert by_uid_task.component_type == "VTODO"

    patched_task = await host.tasks.update(
        db_session,
        user_id,
        task.resource_id,
        PartialTaskFields(summary="Stable task updated"),
    )
    assert patched_task.resource_id == task.resource_id
    updated_task = await host.resources.get_owned_by_uid(db_session, user_id, "stable-todo-1")
    updated_task_parsed = parse(updated_task.raw_data, default_tzid=TEST_USER_TZID)
    assert updated_task_parsed.summary == "Stable task updated"


async def test_sdk_generated_calendar_external_href_and_etag(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id = await _user_id(db_session, runtime_settings)
    host = PluginHost("syncdemo", runtime_settings)

    calendar = await host.collections.create(
        db_session,
        user_id,
        name="Plugin External Cal",
        kind="calendar",
        writable=False,
    )

    fields = EventFields(summary="External event", dtstart=date(2026, 8, 17), time_type="date")
    created = await host.events.create(
        db_session,
        user_id,
        calendar.id,
        fields,
        uid="ext-evt-1",
        external_href="https://example.com/event.ics",
        external_etag='"abc123"',
    )
    assert created.created
    resource = await host.events.get(db_session, user_id, created.resource_id)
    assert resource.external_href == "https://example.com/event.ics"
    assert resource.external_etag == '"abc123"'


async def test_sdk_list_live_in_collection(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id = await _user_id(db_session, runtime_settings)
    host = PluginHost("syncdemo", runtime_settings)

    calendar = await host.collections.create(
        db_session,
        user_id,
        name="Plugin List Cal",
        kind="calendar",
        writable=False,
    )

    event = await host.events.create(
        db_session,
        user_id,
        calendar.id,
        EventFields(summary="List event", dtstart=date(2026, 8, 17), time_type="date"),
        uid="list-evt-1",
    )
    task = await host.tasks.create(
        db_session,
        user_id,
        calendar.id,
        TaskFields(summary="List task", due=date(2026, 8, 18)),
        uid="list-todo-1",
    )

    live = await host.resources.list_live_in_collection(db_session, user_id, calendar.id)
    assert {row.id for row in live} == {event.resource_id, task.resource_id}

    await host.events.delete(db_session, user_id, event.resource_id)
    live_after = await host.resources.list_live_in_collection(db_session, user_id, calendar.id)
    assert len(live_after) == 1
    assert live_after[0].id == task.resource_id


async def test_sdk_local_task_create_with_uid(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id = await _user_id(db_session, runtime_settings)
    host = PluginHost("syncdemo", runtime_settings)

    calendar = await host.collections.create(
        db_session,
        user_id,
        name="Plugin Local UID Cal",
        kind="calendar",
        writable=True,
    )
    host.collections.require_writable(calendar)

    created = await host.tasks.create(
        db_session,
        user_id,
        calendar.id,
        TaskFields(summary="Local UID task", due=date(2026, 8, 19)),
        uid="local-task-1",
    )
    assert created.created
    assert created.uid == "local-task-1"

    resource = await host.resources.get_owned_by_uid(db_session, user_id, "local-task-1")
    assert resource.id == created.resource_id
    assert parse(resource.raw_data, default_tzid=TEST_USER_TZID).summary == "Local UID task"


async def test_snapshot_rejects_other_users_and_distinguishes_same_href_recreation(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user = await _user_id(db_session, runtime_settings)
    other = await _user_id(db_session, runtime_settings)
    host = PluginHost("syncdemo", runtime_settings)
    calendar = await host.collections.create(
        db_session, user, name="Recreation", kind="calendar", writable=True
    )
    snapshot = host.resources.list_live_in_collection_for_snapshot
    with pytest.raises(NotFoundError):
        await snapshot(db_session, other, calendar.id)
    created = await host.tasks.create(
        db_session, user, calendar.id, TaskFields(summary="Same", due=date(2026, 9, 1))
    )
    resource = await host.tasks.get(db_session, user, created.resource_id)
    raw = resource.raw_data
    (before,) = await snapshot(db_session, user, calendar.id)
    await host.tasks.delete(db_session, user, created.resource_id)
    assert await snapshot(db_session, user, calendar.id) == []
    recreated = await host.resources.put(
        db_session, collection_id=calendar.id, href=created.href, raw_data=raw
    )
    (after,) = await snapshot(db_session, user, calendar.id)
    assert recreated.etag == created.etag
    assert before.id == after.id and before.uid == after.uid
    assert before.revision != after.revision

    # 模拟另一事务已经完成一次同内容重建，本会话仍持有较旧的 ORM 对象。
    cached_generation = resource.generation
    await db_session.execute(
        update(DavResource)
        .where(DavResource.id == created.resource_id)
        .values(generation=DavResource.generation + 1)
        .execution_options(synchronize_session=False)
    )
    assert resource.generation == cached_generation
    (newer,) = await snapshot(db_session, user, calendar.id)
    await host.tasks.delete(db_session, user, created.resource_id)
    await host.resources.put(db_session, collection_id=calendar.id, href=created.href, raw_data=raw)
    (latest,) = await snapshot(db_session, user, calendar.id)
    assert latest.revision != newer.revision
