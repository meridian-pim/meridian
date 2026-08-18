"""标签改名/删除、历史 diff、回收站。"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.ids import new_href
from meridian.db.models.collection import DavCollection
from meridian.db.models.resource import DavResource
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.history.service import HistoryService
from meridian.domain.resources.schemas import WriteMeta
from meridian.domain.resources.service import ResourceService
from meridian.domain.tags.repository import TagRepository
from meridian.domain.tags.schemas import normalize_tag_name
from meridian.domain.tags.service import TagService
from meridian.domain.trash.service import TrashService
from meridian.domain.users.service import UserService
from meridian.formats.ical.parse import parse as parse_ical
from tests.conftest import TEST_USER_TZID

pytestmark = pytest.mark.integration

EVENT = """BEGIN:VCALENDAR
PRODID:-//Meridian//test//EN
VERSION:2.0
BEGIN:VEVENT
UID:{uid}
DTSTART;TZID=Asia/Shanghai:20260907T090000
DTEND;TZID=Asia/Shanghai:20260907T100000
SUMMARY:tagged event
CATEGORIES:{categories}
END:VEVENT
END:VCALENDAR
"""

TASK = """BEGIN:VCALENDAR
PRODID:-//Meridian//test//EN
VERSION:2.0
BEGIN:VTODO
UID:{uid}
DTSTART;TZID=Asia/Shanghai:20260908T090000
DUE;TZID=Asia/Shanghai:20260908T180000
SUMMARY:tagged task
CATEGORIES:{categories}
END:VTODO
END:VCALENDAR
"""

CONTACT = """BEGIN:VCARD
VERSION:3.0
UID:{uid}
FN:Tagged Person
N:Person;Tagged;;;
CATEGORIES:{categories}
END:VCARD
"""


async def _user_and_collections(
    session: AsyncSession, runtime: RuntimeSettings
) -> tuple[int, DavCollection, DavCollection]:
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


def _meta(user_id: int) -> WriteMeta:
    return WriteMeta(actor_id=user_id, source="rest")


def _categories(raw: str) -> list[str]:
    return [normalize_tag_name(item) for item in parse_ical(raw).categories]


async def test_rename_tag_rewrites_categories_via_pipeline(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, calendar, _contacts = await _user_and_collections(db_session, runtime_settings)
    resources = ResourceService(runtime_settings)
    created = await resources.put(
        db_session,
        collection_id=calendar.id,
        href=new_href(),
        raw_data=EVENT.format(uid="rename-tag@meridian.test", categories="STUDY,AMC10"),
        meta=_meta(user_id),
    )
    before = await HistoryService().list_for_user(db_session, user_id, created.resource_id)
    assert len(before) == 1

    tags = TagService()
    renamed = await tags.update(
        db_session,
        user_id,
        "study",
        new_name="homework",
        runtime=runtime_settings,
        meta=_meta(user_id),
    )
    assert renamed.name == "homework"
    assert await TagRepository().get_by_name(db_session, user_id, "study") is None

    resource = await db_session.get(DavResource, created.resource_id)
    assert resource is not None
    assert _categories(resource.raw_data) == ["homework", "amc10"]

    versions = await HistoryService().list_for_user(db_session, user_id, created.resource_id)
    assert len(versions) == 2
    assert versions[-1].source == "rest"
    assert versions[-1].change_type == "update"
    assert versions[-1].raw_data is not None
    assert "homework" in versions[-1].raw_data


async def test_delete_tag_removes_categories(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, calendar, _contacts = await _user_and_collections(db_session, runtime_settings)
    resources = ResourceService(runtime_settings)
    created = await resources.put(
        db_session,
        collection_id=calendar.id,
        href=new_href(),
        raw_data=EVENT.format(uid="delete-tag@meridian.test", categories="STUDY,AMC10"),
        meta=_meta(user_id),
    )

    await TagService().delete(db_session, user_id, "amc10", runtime_settings, _meta(user_id))
    assert await TagRepository().get_by_name(db_session, user_id, "amc10") is None

    resource = await db_session.get(DavResource, created.resource_id)
    assert resource is not None
    assert _categories(resource.raw_data) == ["study"]
    remaining = await TagService().list_for_resource(db_session, created.resource_id)
    assert [tag.name for tag in remaining] == ["study"]


async def test_tag_counts_by_kind(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, calendar, contacts = await _user_and_collections(db_session, runtime_settings)
    resources = ResourceService(runtime_settings)
    await resources.put(
        db_session,
        collection_id=calendar.id,
        href=new_href(),
        raw_data=EVENT.format(uid="count-event@meridian.test", categories="Math"),
        meta=_meta(user_id),
    )
    await resources.put(
        db_session,
        collection_id=calendar.id,
        href=new_href(),
        raw_data=TASK.format(uid="count-task@meridian.test", categories="Math"),
        meta=_meta(user_id),
    )
    await resources.put(
        db_session,
        collection_id=contacts.id,
        href=new_href(addressbook=True),
        raw_data=CONTACT.format(uid="count-contact@meridian.test", categories="Math"),
        meta=_meta(user_id),
    )
    extra = await resources.put(
        db_session,
        collection_id=calendar.id,
        href=new_href(),
        raw_data=EVENT.format(uid="count-extra@meridian.test", categories="Math,Other"),
        meta=_meta(user_id),
    )
    await resources.delete(db_session, resource_id=extra.resource_id, meta=_meta(user_id))

    counts = {row.name: row for row in await TagService().list_with_counts(db_session, user_id)}
    math = counts["math"]
    assert math.display_name == "Math"
    assert math.event_count == 1
    assert math.task_count == 1
    assert math.contact_count == 1
    other = counts["other"]
    assert other.event_count == 0
    assert other.task_count == 0
    assert other.contact_count == 0


async def test_trash_list_and_restore(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, calendar, contacts = await _user_and_collections(db_session, runtime_settings)
    resources = ResourceService(runtime_settings)
    event = await resources.put(
        db_session,
        collection_id=calendar.id,
        href=new_href(),
        raw_data=EVENT.format(uid="trash-event@meridian.test", categories="Study"),
        meta=_meta(user_id),
    )
    contact = await resources.put(
        db_session,
        collection_id=contacts.id,
        href=new_href(addressbook=True),
        raw_data=CONTACT.format(uid="trash-contact@meridian.test", categories="Study"),
        meta=_meta(user_id),
    )
    await resources.delete(db_session, resource_id=event.resource_id, meta=_meta(user_id))
    await resources.delete(db_session, resource_id=contact.resource_id, meta=_meta(user_id))

    trash = TrashService(runtime_settings)
    listed = await trash.list(db_session, user_id, type="event", limit=50, cursor=None)
    ids = [item.id for item in listed.items]
    assert event.resource_id in ids
    assert contact.resource_id not in ids

    restored = await trash.restore(db_session, user_id, event.resource_id, _meta(user_id))
    assert restored.resource_id == event.resource_id
    live = await db_session.get(DavResource, event.resource_id)
    assert live is not None
    assert live.deleted_at is None

    after = await trash.list(db_session, user_id, type="event", limit=50, cursor=None)
    assert event.resource_id not in [item.id for item in after.items]

    versions = await HistoryService().list_for_user(db_session, user_id, event.resource_id)
    assert versions[-1].change_type == "restore"
    assert versions[-1].source == "rest"
