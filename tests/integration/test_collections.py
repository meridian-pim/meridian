"""集合更新与软删除。"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.errors import ConflictError, InvalidPayloadError, ReadOnlyCollectionError
from meridian.core.ids import new_href
from meridian.db.models.collection import DavCollection
from meridian.db.models.resource import DavResource
from meridian.db.models.sync import CollectionChange
from meridian.db.models.version import ResourceVersion
from meridian.db.types import ActorType, ChangeSource, CollectionType, JournalChangeType, SourceType
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.repository import CollectionRepository
from meridian.domain.collections.service import CollectionService
from meridian.domain.resources.schemas import WriteMeta
from meridian.domain.resources.service import ResourceService
from meridian.domain.users.service import UserService
from tests.conftest import TEST_USER_TZID

pytestmark = pytest.mark.integration

SYNC_META = WriteMeta(actor_type=ActorType.EXTERNAL, actor_id=1, source=ChangeSource.SYNC)
SYSTEM_META = WriteMeta(actor_type=ActorType.SYSTEM, source=ChangeSource.JOB)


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
    assert external.color is None


async def test_update_external_collection_allows_color_and_order(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, _calendar = await _user_and_calendar(db_session, runtime_settings)
    external = await _add_collection(
        db_session, user_id=user_id, slug="external-cal", source_type=SourceType.EXTERNAL
    )
    service = CollectionService()
    colored = await service.update(db_session, external.id, color="#112233")
    assert colored.color == "#112233"
    ordered = await service.update(db_session, external.id, display_order=4)
    assert ordered.display_order == 4
    await db_session.refresh(external)
    assert external.name == "external-cal"
    assert external.color == "#112233"
    assert external.display_order == 4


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


async def test_restore_collection_round_trip_restores_children(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, _calendar = await _user_and_calendar(db_session, runtime_settings)
    extra = await CollectionService().create_with_slug(
        db_session,
        user_id=user_id,
        collection_type=CollectionType.CALENDAR,
        slug=f"work-{uuid.uuid4().hex[:8]}",
        name="Work",
        runtime=runtime_settings,
    )
    resources = ResourceService(runtime_settings)
    created = await resources.put(
        db_session,
        collection_id=extra.id,
        href=new_href(),
        raw_data=_event(f"restore-{uuid.uuid4().hex}@meridian.test"),
    )
    await CollectionService().soft_delete(db_session, extra.id, runtime=runtime_settings)
    await db_session.refresh(extra)
    assert extra.deleted_at is not None
    child = await db_session.get(DavResource, created.resource_id)
    assert child is not None
    assert child.deleted_at is not None

    restored = await CollectionService().restore(db_session, extra.id, runtime=runtime_settings)
    assert restored.deleted_at is None
    child = await db_session.get(DavResource, created.resource_id)
    assert child is not None
    assert child.deleted_at is None
    creates = list(
        (
            await db_session.scalars(
                select(CollectionChange).where(
                    CollectionChange.collection_id == extra.id,
                    CollectionChange.change_type == JournalChangeType.CREATE,
                )
            )
        ).all()
    )
    assert any(row.resource_id == created.resource_id for row in creates)


async def test_restore_collection_slug_collision_is_conflict(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, _calendar = await _user_and_calendar(db_session, runtime_settings)
    slug = f"dup-{uuid.uuid4().hex[:8]}"
    original = await CollectionService().create_with_slug(
        db_session,
        user_id=user_id,
        collection_type=CollectionType.CALENDAR,
        slug=slug,
        name="Original",
        runtime=runtime_settings,
    )
    await CollectionService().soft_delete(db_session, original.id, runtime=runtime_settings)
    occupant = await CollectionService().create_with_slug(
        db_session,
        user_id=user_id,
        collection_type=CollectionType.CALENDAR,
        slug=slug,
        name="Occupant",
        runtime=runtime_settings,
    )
    with pytest.raises(ConflictError, match="slug") as caught:
        await CollectionService().restore(db_session, original.id, runtime=runtime_settings)
    assert caught.value.code == "conflict"
    assert caught.value.detail.get("occupant_id") == occupant.id
    await db_session.refresh(original)
    assert original.deleted_at is not None
    await db_session.refresh(occupant)
    assert occupant.deleted_at is None


async def test_create_collection_maps_concurrent_slug_conflict(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, _calendar = await _user_and_calendar(db_session, runtime_settings)
    slug = f"race-{uuid.uuid4().hex[:8]}"
    service = CollectionService()
    await service.create_with_slug(
        db_session,
        user_id=user_id,
        collection_type=CollectionType.CALENDAR,
        slug=slug,
        name="First",
        runtime=runtime_settings,
    )

    async def stale_precheck(*_args: object, **_kwargs: object) -> None:
        return None

    monkeypatch.setattr(CollectionRepository, "get_by_slug", stale_precheck)
    with pytest.raises(ConflictError, match="集合已存在") as caught:
        await service.create_with_slug(
            db_session,
            user_id=user_id,
            collection_type=CollectionType.CALENDAR,
            slug=slug,
            name="Racing request",
            runtime=runtime_settings,
        )

    assert caught.value.detail.get("slug") == slug
    rows = list(
        (
            await db_session.scalars(
                select(DavCollection).where(
                    DavCollection.user_id == user_id,
                    DavCollection.slug == slug,
                    DavCollection.deleted_at.is_(None),
                )
            )
        ).all()
    )
    assert len(rows) == 1


async def test_soft_delete_generated_requires_force(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, _calendar = await _user_and_calendar(db_session, runtime_settings)
    collection = await _add_collection(
        db_session, user_id=user_id, slug="plugin-demo-cal", source_type=SourceType.GENERATED
    )
    with pytest.raises(InvalidPayloadError, match="force") as caught:
        await CollectionService().soft_delete(db_session, collection.id, runtime=runtime_settings)
    assert caught.value.detail.get("force_required") is True
    await db_session.refresh(collection)
    assert collection.deleted_at is None

    await CollectionService().soft_delete(
        db_session, collection.id, runtime=runtime_settings, force=True
    )
    await db_session.refresh(collection)
    assert collection.deleted_at is not None


async def test_generated_collection_cascade_delete_and_restore_tracks_child_writes(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, _calendar = await _user_and_calendar(db_session, runtime_settings)
    collection = await _add_collection(
        db_session, user_id=user_id, slug="plugin-demo-restore", source_type=SourceType.GENERATED
    )
    created = await ResourceService(runtime_settings).put(
        db_session,
        collection_id=collection.id,
        href=new_href(),
        raw_data=_event(f"generated-{uuid.uuid4().hex}@meridian.test"),
        meta=SYSTEM_META,
    )

    service = CollectionService()
    await service.soft_delete(db_session, collection.id, runtime=runtime_settings, force=True)
    await db_session.refresh(collection)
    resource = await db_session.get(DavResource, created.resource_id)
    assert collection.deleted_at is not None
    assert resource is not None
    assert resource.deleted_at is not None

    await service.restore(db_session, collection.id, runtime=runtime_settings)
    await db_session.refresh(collection)
    await db_session.refresh(resource)
    restored_collection = await db_session.get(DavCollection, collection.id)
    assert restored_collection is not None and restored_collection.deleted_at is None
    restored_resource = await db_session.get(DavResource, created.resource_id)
    assert restored_resource is not None and restored_resource.deleted_at is None

    changes = list(
        (
            await db_session.scalars(
                select(CollectionChange).where(
                    CollectionChange.collection_id == collection.id,
                    CollectionChange.resource_id == created.resource_id,
                )
            )
        ).all()
    )
    assert [row.change_type for row in changes] == [
        JournalChangeType.CREATE,
        JournalChangeType.DELETE,
        JournalChangeType.CREATE,
    ]
    versions = list(
        (
            await db_session.scalars(
                select(ResourceVersion)
                .where(ResourceVersion.resource_id == created.resource_id)
                .order_by(ResourceVersion.version_no)
            )
        ).all()
    )
    assert [(row.change_type, row.actor_type, row.source) for row in versions] == [
        ("delete", ActorType.SYSTEM, ChangeSource.JOB),
        ("restore", ActorType.SYSTEM, ChangeSource.JOB),
    ]


async def test_soft_delete_highlights_rejected(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, _calendar = await _user_and_calendar(db_session, runtime_settings)
    highlights = await CollectionService().ensure_highlights(db_session, user_id, runtime_settings)
    with pytest.raises(ReadOnlyCollectionError, match="Highlights"):
        await CollectionService().soft_delete(
            db_session, highlights.id, runtime=runtime_settings, force=True
        )
    await db_session.refresh(highlights)
    assert highlights.deleted_at is None


async def test_soft_delete_external_collection_unsubscribes_children(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, _calendar = await _user_and_calendar(db_session, runtime_settings)
    external = await _add_collection(
        db_session, user_id=user_id, slug="ext-cal", source_type=SourceType.EXTERNAL
    )
    resources = ResourceService(runtime_settings)
    created = []
    for index in range(2):
        created.append(
            await resources.put(
                db_session,
                collection_id=external.id,
                href=new_href(),
                raw_data=_event(f"ext-{index}-{uuid.uuid4().hex}@meridian.test", f"e{index}"),
                meta=SYNC_META,
            )
        )
    resource_ids = [row.resource_id for row in created]

    await CollectionService().soft_delete(db_session, external.id, runtime=runtime_settings)
    await db_session.refresh(external)
    assert external.deleted_at is not None
    for resource_id in resource_ids:
        resource = await db_session.get(DavResource, resource_id)
        assert resource is not None
        assert resource.deleted_at is not None


async def test_create_user_creates_highlights_collection(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, _calendar = await _user_and_calendar(db_session, runtime_settings)
    highlights = await db_session.scalar(
        select(DavCollection).where(
            DavCollection.user_id == user_id,
            DavCollection.slug == runtime_settings.collections.default_highlights_slug,
            DavCollection.deleted_at.is_(None),
        )
    )
    assert highlights is not None
    assert highlights.source_type == SourceType.GENERATED
    assert highlights.type == CollectionType.CALENDAR
    assert highlights.supported_components == ["VEVENT"]


async def test_ensure_highlights_strips_vtodo(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, _calendar = await _user_and_calendar(db_session, runtime_settings)
    service = CollectionService()
    highlights = await service.ensure_highlights(db_session, user_id, runtime_settings)
    highlights.supported_components = ["VEVENT", "VTODO"]
    await db_session.flush()
    again = await service.ensure_highlights(db_session, user_id, runtime_settings)
    assert again.id == highlights.id
    assert again.supported_components == ["VEVENT"]


async def test_ensure_highlights_is_idempotent(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, _calendar = await _user_and_calendar(db_session, runtime_settings)
    service = CollectionService()
    first = await service.ensure_highlights(db_session, user_id, runtime_settings)
    second = await service.ensure_highlights(db_session, user_id, runtime_settings)
    assert first.id == second.id


async def test_ensure_highlights_relocates_local_slug_occupant(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, _calendar = await _user_and_calendar(db_session, runtime_settings)
    service = CollectionService()
    occupant = await service.ensure_highlights(db_session, user_id, runtime_settings)
    occupant.source_type = SourceType.LOCAL
    occupant.name = "My Highlights"
    await db_session.flush()

    highlights = await service.ensure_highlights(db_session, user_id, runtime_settings)
    assert highlights.source_type == SourceType.GENERATED
    assert highlights.slug == runtime_settings.collections.default_highlights_slug
    assert highlights.id != occupant.id
    await db_session.refresh(occupant)
    assert occupant.slug != highlights.slug
    assert occupant.source_type == SourceType.LOCAL


async def test_create_with_slug_rejects_reserved_highlights_slug(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, _calendar = await _user_and_calendar(db_session, runtime_settings)
    with pytest.raises(ConflictError, match="Highlights"):
        await CollectionService().create_with_slug(
            db_session,
            user_id=user_id,
            collection_type=CollectionType.CALENDAR,
            slug=runtime_settings.collections.default_highlights_slug,
            name="Nope",
            runtime=runtime_settings,
        )


async def test_update_generated_allows_color_and_display_order(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, _calendar = await _user_and_calendar(db_session, runtime_settings)
    service = CollectionService()
    highlights = await service.ensure_highlights(db_session, user_id, runtime_settings)

    colored = await service.update(db_session, highlights.id, color="#112233")
    assert colored.color == "#112233"

    with pytest.raises(ReadOnlyCollectionError):
        await service.update(db_session, highlights.id, name="Nope")
    await db_session.refresh(highlights)
    assert highlights.name == runtime_settings.collections.default_highlights_name

    ordered = await service.update(db_session, highlights.id, display_order=9)
    assert ordered.display_order == 9
