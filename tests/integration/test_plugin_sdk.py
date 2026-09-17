"""插件宿主 SDK：只读日历 put、可写通讯录、工时 CRUD。"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.errors import ReadOnlyCollectionError
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.contacts.schemas import ContactFields
from meridian.domain.events.schemas import EventFields, PartialEventFields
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
    with pytest.raises(ReadOnlyCollectionError):
        await host.collections.delete(db_session, user_id, calendar.id)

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
