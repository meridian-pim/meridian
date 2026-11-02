"""标签改名/删除、历史 diff、回收站。"""

from __future__ import annotations

import datetime
import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.errors import InvalidPayloadError
from meridian.core.ids import new_href
from meridian.db.models.collection import DavCollection
from meridian.db.models.resource import DavResource
from meridian.db.models.tag import Tag
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.history.service import HistoryService
from meridian.domain.resources.repository import ResourceRepository
from meridian.domain.resources.schemas import WriteMeta
from meridian.domain.resources.service import ResourceService
from meridian.domain.tags.repository import TagRepository
from meridian.domain.tags.schemas import normalize_tag_name
from meridian.domain.tags.service import TagService
from meridian.domain.trash.service import TrashService
from meridian.domain.users.service import UserService
from meridian.formats.ical.parse import parse as parse_ical
from meridian.formats.vcard.structure import parse_card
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


def _vcard_categories(raw: str | bytes) -> list[str]:
    prop = parse_card(raw).get("CATEGORIES")
    if prop is None:
        return []
    return [part.strip() for part in prop.value.split(",") if part.strip()]


async def _rewrite_then_finalize(
    session: AsyncSession,
    user_id: int,
    name: str,
    *,
    new_name: str | None,
    runtime: RuntimeSettings,
    meta: WriteMeta,
    apply_color: bool = False,
    color: str | None = None,
    target_existed: bool = False,
    limit: int = 50,
) -> Tag | None:
    tags = TagService()
    while True:
        n = await tags.rewrite_chunk(
            session,
            user_id,
            name,
            new_display=new_name,
            runtime=runtime,
            meta=meta,
            limit=limit,
        )
        if n == 0:
            break
    return await tags.finalize(
        session,
        user_id,
        name,
        new_name=new_name,
        apply_color=apply_color,
        color=color,
        target_existed=target_existed,
    )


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

    renamed = await _rewrite_then_finalize(
        db_session,
        user_id,
        "study",
        new_name="homework",
        runtime=runtime_settings,
        meta=_meta(user_id),
    )
    assert renamed is not None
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

    await _rewrite_then_finalize(
        db_session,
        user_id,
        "amc10",
        new_name=None,
        runtime=runtime_settings,
        meta=_meta(user_id),
    )
    assert await TagRepository().get_by_name(db_session, user_id, "amc10") is None

    resource = await db_session.get(DavResource, created.resource_id)
    assert resource is not None
    assert _categories(resource.raw_data) == ["study"]
    remaining = await TagService().list_for_resource(db_session, created.resource_id)
    assert [tag.name for tag in remaining] == ["study"]


async def test_merge_tag_moves_resources_and_dedups_categories(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, calendar, _contacts = await _user_and_collections(db_session, runtime_settings)
    resources = ResourceService(runtime_settings)
    both = await resources.put(
        db_session,
        collection_id=calendar.id,
        href=new_href(),
        raw_data=EVENT.format(uid="merge-both@meridian.test", categories="STUDY,HOMEWORK"),
        meta=_meta(user_id),
    )
    only_old = await resources.put(
        db_session,
        collection_id=calendar.id,
        href=new_href(),
        raw_data=EVENT.format(uid="merge-old@meridian.test", categories="STUDY"),
        meta=_meta(user_id),
    )
    only_new = await resources.put(
        db_session,
        collection_id=calendar.id,
        href=new_href(),
        raw_data=EVENT.format(uid="merge-new@meridian.test", categories="HOMEWORK"),
        meta=_meta(user_id),
    )

    merged = await _rewrite_then_finalize(
        db_session,
        user_id,
        "study",
        new_name="homework",
        runtime=runtime_settings,
        meta=_meta(user_id),
        target_existed=True,
    )
    assert merged is not None
    assert merged.name == "homework"
    assert await TagRepository().get_by_name(db_session, user_id, "study") is None

    both_row = await db_session.get(DavResource, both.resource_id)
    old_row = await db_session.get(DavResource, only_old.resource_id)
    new_row = await db_session.get(DavResource, only_new.resource_id)
    assert both_row is not None and old_row is not None and new_row is not None
    assert _categories(both_row.raw_data) == ["homework"]
    assert _categories(old_row.raw_data) == ["homework"]
    assert _categories(new_row.raw_data) == ["homework"]

    for resource_id in (both.resource_id, only_old.resource_id, only_new.resource_id):
        names = [tag.name for tag in await TagService().list_for_resource(db_session, resource_id)]
        assert names == ["homework"]


async def test_rename_tag_rewrites_vcard_categories(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, _calendar, contacts = await _user_and_collections(db_session, runtime_settings)
    created = await ResourceService(runtime_settings).put(
        db_session,
        collection_id=contacts.id,
        href=new_href(addressbook=True),
        raw_data=CONTACT.format(uid="rename-vcard@meridian.test", categories="STUDY,AMC10"),
        meta=_meta(user_id),
    )

    renamed = await _rewrite_then_finalize(
        db_session,
        user_id,
        "study",
        new_name="homework",
        runtime=runtime_settings,
        meta=_meta(user_id),
    )
    assert renamed is not None
    assert renamed.name == "homework"

    resource = await db_session.get(DavResource, created.resource_id)
    assert resource is not None
    values = _vcard_categories(resource.raw_data)
    assert [normalize_tag_name(item) for item in values] == ["homework", "amc10"]
    names = [
        tag.name for tag in await TagService().list_for_resource(db_session, created.resource_id)
    ]
    assert names == ["amc10", "homework"]


async def test_update_color_sets_clears_and_rejects(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, calendar, _contacts = await _user_and_collections(db_session, runtime_settings)
    await ResourceService(runtime_settings).put(
        db_session,
        collection_id=calendar.id,
        href=new_href(),
        raw_data=EVENT.format(uid="color-tag@meridian.test", categories="Math"),
        meta=_meta(user_id),
    )
    tags = TagService()
    colored = await tags.update(db_session, user_id, "math", color="#AaBb12")
    assert colored.color == "#AaBb12"
    cleared_empty = await tags.update(db_session, user_id, "math", color="")
    assert cleared_empty.color is None
    await tags.update(db_session, user_id, "math", color="#112233")
    cleared_null = await tags.update(db_session, user_id, "math", color=None)
    assert cleared_null.color is None
    with pytest.raises(InvalidPayloadError, match="#RRGGBB"):
        await tags.update(db_session, user_id, "math", color="red")
    with pytest.raises(InvalidPayloadError, match="#RRGGBB"):
        await tags.update(db_session, user_id, "math", color="#RGB")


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


async def test_trash_filters_dates_search_types_and_order(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, calendar, contacts = await _user_and_collections(db_session, runtime_settings)
    deleted_at = datetime.datetime(2026, 10, 1, tzinfo=datetime.UTC)
    special_data = "BEGIN:VEVENT\nSUMMARY:needle\\%_target\nEND:VEVENT"
    rows = [
        DavResource(
            collection_id=calendar.id,
            href=new_href(),
            uid="trash-filter-event",
            component_type="VEVENT",
            raw_data=special_data,
            content_type="text/calendar",
            etag="etag-event",
            content_hash="hash-event",
            size_bytes=len(special_data),
            deleted_at=deleted_at,
        ),
        DavResource(
            collection_id=calendar.id,
            href=new_href(),
            uid="trash-filter-task",
            component_type="VTODO",
            raw_data="SUMMARY:needle match",
            content_type="text/calendar",
            etag="etag-task",
            content_hash="hash-task",
            size_bytes=18,
            deleted_at=deleted_at + datetime.timedelta(days=1),
        ),
        DavResource(
            collection_id=contacts.id,
            href=new_href(addressbook=True),
            uid="trash-filter-contact",
            component_type="VCARD",
            raw_data="FN:needle match",
            content_type="text/vcard",
            etag="etag-contact",
            content_hash="hash-contact",
            size_bytes=15,
            deleted_at=deleted_at + datetime.timedelta(days=2),
        ),
        DavResource(
            collection_id=calendar.id,
            href=new_href(),
            uid="trash-filter-other",
            # 回收站的“其他类型”筛选必须能覆盖库中未知的 DAV 组件。
            component_type="VFREEBUSY",
            raw_data="BEGIN:VFREEBUSY\nSUMMARY:other entry\nEND:VFREEBUSY",
            content_type="text/calendar",
            etag="etag-other",
            content_hash="hash-other",
            size_bytes=50,
            deleted_at=deleted_at + datetime.timedelta(days=3),
        ),
    ]
    db_session.add_all(rows)
    await db_session.flush()

    trash = TrashService(runtime_settings)
    matched = await trash.list(
        db_session,
        user_id,
        types=["event", "task"],
        q=r"needle\%_target",
        deleted_after=deleted_at,
        deleted_before=deleted_at + datetime.timedelta(days=2),
        order="asc",
        limit=10,
    )
    assert [row.uid for row in matched.items] == ["trash-filter-event"]

    with_other = await trash.list(
        db_session, user_id, types=["event", "other"], order="desc", limit=10
    )
    assert {row.uid for row in with_other.items} == {
        "trash-filter-event",
        "trash-filter-other",
    }
    other_only = await trash.list(db_session, user_id, types=["other"], limit=10)
    assert [row.uid for row in other_only.items] == ["trash-filter-other"]

    unfiltered = await trash.list(db_session, user_id, types=[], order="desc", limit=10)
    assert [row.uid for row in unfiltered.items] == [
        "trash-filter-other",
        "trash-filter-contact",
        "trash-filter-task",
        "trash-filter-event",
    ]

    first_ascending = await trash.list(db_session, user_id, types=[], order="asc", limit=2)
    assert [row.uid for row in first_ascending.items] == [
        "trash-filter-event",
        "trash-filter-task",
    ]
    assert first_ascending.next_cursor is not None
    next_ascending = await trash.list(
        db_session,
        user_id,
        types=[],
        order="asc",
        limit=2,
        cursor=first_ascending.next_cursor,
    )
    assert [row.uid for row in next_ascending.items] == [
        "trash-filter-contact",
        "trash-filter-other",
    ]

    first_descending = await trash.list(db_session, user_id, types=[], order="desc", limit=1)
    assert first_descending.next_cursor is not None
    next_descending = await trash.list(
        db_session,
        user_id,
        types=[],
        order="desc",
        limit=1,
        cursor=first_descending.next_cursor,
    )
    assert [row.uid for row in next_descending.items] == ["trash-filter-contact"]

    no_types = await ResourceRepository().list_deleted_for_user(
        db_session, user_id, component_types=(), limit=10
    )
    assert no_types == []
