"""集合更新与软删除。"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.errors import InvalidPayloadError, ReadOnlyCollectionError
from meridian.core.ids import new_href
from meridian.db.models.collection import DavCollection
from meridian.db.models.resource import DavResource
from meridian.db.models.sync import CollectionChange
from meridian.db.types import CollectionType, JournalChangeType, SourceType
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import CollectionService
from meridian.domain.resources.service import ResourceService
from meridian.domain.users.service import UserService
from tests.conftest import TEST_USER_TZID

pytestmark = pytest.mark.integration


def _event(uid: str, summary: str = "s") -> bytes:
    return (
        "BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VEVENT\n"
        f"UID:{uid}\nDTSTART:20260901T010000Z\nDTEND:20260901T020000Z\n"
        f"SUMMARY:{summary}\nEND:VEVENT\nEND:VCALENDAR\n"
    ).encode()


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


async def _add_collection(
    session: AsyncSession,
    *,
    user_id: int,
    slug: str,
    source_type: str,
) -> DavCollection:
    collection = DavCollection(
        user_id=user_id,
        type=CollectionType.CALENDAR,
        slug=slug,
        name=slug,
        source_type=source_type,
        supported_components=["VEVENT", "VTODO"],
    )
    session.add(collection)
    await session.flush()
    return collection


async def test_update_local_calendar_fields_persist(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    _user_id, calendar = await _user_and_calendar(db_session, runtime_settings)
    seq_before = calendar.sync_seq
    service = CollectionService()

    updated = await service.update(
        db_session,
        calendar.id,
        name="  Family Calendar  ",
        description="家庭日历",
        color="#ff5500",
        display_order=7,
    )
    assert updated.id == calendar.id
    await db_session.refresh(calendar)
    assert calendar.name == "Family Calendar"
    assert calendar.description == "家庭日历"
    assert calendar.color == "#ff5500"
    assert calendar.display_order == 7
    assert calendar.sync_seq == seq_before

    changes = list(
        (
            await db_session.scalars(
                select(CollectionChange).where(CollectionChange.collection_id == calendar.id)
            )
        ).all()
    )
    assert changes == []


async def test_update_invalid_color_rejected(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    _user_id, calendar = await _user_and_calendar(db_session, runtime_settings)
    original_color = calendar.color
    service = CollectionService()
    with pytest.raises(InvalidPayloadError):
        await service.update(db_session, calendar.id, color="not-a-color")
    await db_session.refresh(calendar)
    assert calendar.color == original_color


async def test_update_external_collection_rejected(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, _calendar = await _user_and_calendar(db_session, runtime_settings)
    external = await _add_collection(
        db_session, user_id=user_id, slug="external-cal", source_type=SourceType.EXTERNAL
    )
    with pytest.raises(ReadOnlyCollectionError):
        await CollectionService().update(db_session, external.id, name="Nope")
    await db_session.refresh(external)
    assert external.name == "external-cal"


async def test_soft_delete_local_calendar_deletes_resources_and_journals(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    _user_id, calendar = await _user_and_calendar(db_session, runtime_settings)
    resources = ResourceService(runtime_settings)
    created = []
    for index in range(2):
        created.append(
            await resources.put(
                db_session,
                collection_id=calendar.id,
                href=new_href(),
                raw_data=_event(f"col-{index}-{uuid.uuid4().hex}@meridian.test", f"e{index}"),
            )
        )
    await db_session.refresh(calendar)
    seq_before = calendar.sync_seq
    resource_ids = [row.resource_id for row in created]

    await CollectionService().soft_delete(db_session, calendar.id, runtime=runtime_settings)
    await db_session.refresh(calendar)
    assert calendar.deleted_at is not None
    assert calendar.sync_seq == seq_before + len(resource_ids)

    for resource_id in resource_ids:
        resource = await db_session.get(DavResource, resource_id)
        assert resource is not None
        assert resource.deleted_at is not None

    delete_rows = list(
        (
            await db_session.scalars(
                select(CollectionChange).where(
                    CollectionChange.collection_id == calendar.id,
                    CollectionChange.change_type == JournalChangeType.DELETE,
                )
            )
        ).all()
    )
    assert {row.resource_id for row in delete_rows} == set(resource_ids)


async def test_soft_delete_readonly_collection_rejected(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, _calendar = await _user_and_calendar(db_session, runtime_settings)
    service = CollectionService()
    for source_type, slug in (
        (SourceType.EXTERNAL, "ext-cal"),
        (SourceType.GENERATED, "gen-cal"),
    ):
        collection = await _add_collection(
            db_session, user_id=user_id, slug=slug, source_type=source_type
        )
        with pytest.raises(ReadOnlyCollectionError):
            await service.soft_delete(db_session, collection.id, runtime=runtime_settings)
        await db_session.refresh(collection)
        assert collection.deleted_at is None
