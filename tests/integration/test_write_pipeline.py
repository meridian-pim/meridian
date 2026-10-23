"""统一写入管线不变量。"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import replace
from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import FrozenClock, set_clock
from meridian.core.config import Settings
from meridian.core.errors import (
    ConflictError,
    PermissionDeniedError,
    PreconditionFailedError,
    ReadOnlyCollectionError,
    ResourceTooLargeError,
)
from meridian.core.ids import new_href
from meridian.db.models.calendar_index import CalendarIndex, CalendarOccurrence
from meridian.db.models.collection import DavCollection
from meridian.db.models.contact_index import ContactIndex
from meridian.db.models.external import ExternalSource
from meridian.db.models.resource import DavResource
from meridian.db.models.sync import CollectionChange
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.db.types import (
    ActorType,
    ChangeSource,
    ComponentType,
    GeneratedKind,
    JournalChangeType,
    SourceType,
)
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import CollectionService
from meridian.domain.resources.schemas import WriteMeta
from meridian.domain.resources.service import ResourceService, run_after_commit_hooks
from meridian.domain.tasks.service import TaskService
from meridian.domain.users.service import UserService
from meridian.formats.ical.serialize import set_master_text
from tests.conftest import TEST_USER_TZID

pytestmark = pytest.mark.integration

SAMPLE = """BEGIN:VCALENDAR
PRODID:-//Meridian//test//EN
VERSION:2.0
BEGIN:VEVENT
UID:pipeline-event@meridian.test
DTSTART;TZID=Asia/Shanghai:20260907T090000
DTEND;TZID=Asia/Shanghai:20260907T100000
SUMMARY:AMC 数论练习
CATEGORIES:STUDY,AMC10
RRULE:FREQ=WEEKLY;COUNT=6
X-MERIDIAN-TOPIC:number-theory
BEGIN:VALARM
TRIGGER:-PT30M
ACTION:DISPLAY
DESCRIPTION:Reminder
END:VALARM
END:VEVENT
END:VCALENDAR
""".encode()

SAMPLE_VCARD = b"""BEGIN:VCARD
VERSION:3.0
UID:pipeline-contact@meridian.test
FN:Ada Lovelace
N:Lovelace;Ada;;;
EMAIL;TYPE=INTERNET:ada@example.test
TEL;TYPE=CELL:+15550100
CATEGORIES:Math
END:VCARD
"""

SAMPLE_VTODO = """BEGIN:VCALENDAR
PRODID:-//Meridian//test//EN
VERSION:2.0
BEGIN:VTODO
UID:pipeline-task@meridian.test
DTSTART;TZID=Asia/Shanghai:20260908T090000
DUE;TZID=Asia/Shanghai:20260908T180000
SUMMARY:写作业
PERCENT-COMPLETE:0
STATUS:NEEDS-ACTION
END:VTODO
END:VCALENDAR
""".encode()

SAMPLE_HIGHLIGHT = """BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:hl-1@meridian.test
DTSTART;VALUE=DATE:20260817
DTEND;VALUE=DATE:20260818
SUMMARY:test
END:VEVENT
END:VCALENDAR
"""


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


def _system_meta() -> WriteMeta:
    return WriteMeta(actor_type=ActorType.SYSTEM, source=ChangeSource.JOB)


def _sync_meta(source_id: int) -> WriteMeta:
    return WriteMeta(actor_type=ActorType.EXTERNAL, actor_id=source_id, source=ChangeSource.SYNC)


async def _generated_calendar(session: AsyncSession, user_id: int) -> DavCollection:
    return await CollectionService().create_with_slug(
        session,
        user_id=user_id,
        collection_type="calendar",
        slug=f"hl-{uuid.uuid4().hex[:8]}",
        name="Highlights",
        source_type=SourceType.GENERATED,
        supported_components=["VEVENT", "VTODO"],
    )


async def _external_source(session: AsyncSession, user_id: int) -> ExternalSource:
    source = ExternalSource(
        user_id=user_id,
        name="remote",
        kind="caldav",
        base_url="https://cal.example.test/",
    )
    session.add(source)
    await session.flush()
    return source


async def _external_calendar(session: AsyncSession, user_id: int) -> DavCollection:
    return await CollectionService().create_with_slug(
        session,
        user_id=user_id,
        collection_type="calendar",
        slug=f"ext-{uuid.uuid4().hex[:8]}",
        name="External",
        source_type=SourceType.EXTERNAL,
        supported_components=["VEVENT", "VTODO"],
    )


def _event(uid: str, summary: str = "s") -> bytes:
    return (
        "BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VEVENT\n"
        f"UID:{uid}\nDTSTART:20260901T010000Z\nDTEND:20260901T020000Z\n"
        f"SUMMARY:{summary}\nEND:VEVENT\nEND:VCALENDAR\n"
    ).encode()


async def test_idempotent_put_does_not_bump_seq(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    _user_id, calendar = await _user_and_calendar(db_session, runtime_settings)
    service = ResourceService(runtime_settings)
    href = new_href()
    first = await service.put(db_session, collection_id=calendar.id, href=href, raw_data=SAMPLE)
    await db_session.refresh(calendar)
    seq_after_first = calendar.sync_seq
    second = await service.put(db_session, collection_id=calendar.id, href=href, raw_data=SAMPLE)
    assert second.idempotent is True
    assert second.etag == first.etag
    versions = await service.history.list_versions(db_session, first.resource_id)
    assert len(versions) == 1
    await db_session.refresh(calendar)
    assert calendar.sync_seq == seq_after_first


async def test_if_match_mismatch(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    _user_id, calendar = await _user_and_calendar(db_session, runtime_settings)
    service = ResourceService(runtime_settings)
    href = new_href()
    await service.put(db_session, collection_id=calendar.id, href=href, raw_data=SAMPLE)
    with pytest.raises(PreconditionFailedError):
        await service.put(
            db_session,
            collection_id=calendar.id,
            href=href,
            raw_data=set_master_text(SAMPLE, "SUMMARY", "x"),
            meta=WriteMeta(if_match='"deadbeefdeadbeefdeadbeefdeadbeef"'),
        )


async def test_soft_delete_restore_and_history(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    _user_id, calendar = await _user_and_calendar(db_session, runtime_settings)
    service = ResourceService(runtime_settings)
    href = new_href()
    created = await service.put(db_session, collection_id=calendar.id, href=href, raw_data=SAMPLE)
    await service.put(
        db_session,
        collection_id=calendar.id,
        href=href,
        raw_data=set_master_text(SAMPLE, "SUMMARY", "改标题"),
        meta=WriteMeta(if_match=created.etag),
    )
    versions_before = await service.history.list_versions(db_session, created.resource_id)
    assert len(versions_before) == 2

    await service.delete(db_session, resource_id=created.resource_id)
    resource = await db_session.get(DavResource, created.resource_id)
    assert resource is not None
    assert resource.deleted_at is not None
    assert resource.raw_data
    idx = await db_session.get(CalendarIndex, created.resource_id)
    assert idx is None

    restored = await service.restore(db_session, resource_id=created.resource_id)
    versions = await service.history.list_versions(db_session, created.resource_id)
    assert versions[-1].change_type == "restore"
    assert versions[-1].restored_from == 2
    assert versions[0].raw_data == versions_before[0].raw_data
    assert restored.created is True
    idx = await db_session.get(CalendarIndex, created.resource_id)
    assert idx is not None
    occ = list(
        (
            await db_session.scalars(
                select(CalendarOccurrence).where(
                    CalendarOccurrence.resource_id == created.resource_id
                )
            )
        ).all()
    )
    assert occ


async def test_reindex_idempotent(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    _user_id, calendar = await _user_and_calendar(db_session, runtime_settings)
    service = ResourceService(runtime_settings)
    href = new_href()
    created = await service.put(db_session, collection_id=calendar.id, href=href, raw_data=SAMPLE)
    before = await _projection_snapshot(db_session, created.resource_id)
    await db_session.refresh(calendar)
    seq = calendar.sync_seq
    count = await service.reindex(db_session, collection_id=calendar.id)
    assert count >= 1
    after = await _projection_snapshot(db_session, created.resource_id)
    assert before == after
    await db_session.refresh(calendar)
    assert calendar.sync_seq == seq
    versions = await service.history.list_versions(db_session, created.resource_id)
    assert len(versions) == 1


async def test_readonly_collection_rejected(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    _user_id, calendar = await _user_and_calendar(db_session, runtime_settings)
    calendar.source_type = SourceType.EXTERNAL
    await db_session.flush()
    service = ResourceService(runtime_settings)
    with pytest.raises(ReadOnlyCollectionError):
        await service.put(db_session, collection_id=calendar.id, href=new_href(), raw_data=SAMPLE)


async def test_seq_strictly_increasing_under_concurrency(
    integration_settings: Settings, runtime_settings: RuntimeSettings, migrated_database: None
) -> None:
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    service = ResourceService(runtime_settings)

    async with session_scope(factory) as session:
        _user_id, calendar = await _user_and_calendar(session, runtime_settings)
        collection_id = calendar.id

    async def _write(index: int) -> None:
        async with session_scope(factory) as session:
            await service.put(
                session,
                collection_id=collection_id,
                href=new_href(),
                raw_data=_event(f"concurrent-{index}@meridian.test", f"e{index}"),
            )

    await asyncio.gather(*[_write(i) for i in range(8)])

    async with session_scope(factory) as session:
        seqs = list(
            (
                await session.scalars(
                    select(CollectionChange.seq)
                    .where(CollectionChange.collection_id == collection_id)
                    .order_by(CollectionChange.seq)
                )
            ).all()
        )
        assert seqs == list(range(1, len(seqs) + 1))
        max_seq = await session.scalar(
            select(func.max(CollectionChange.seq)).where(
                CollectionChange.collection_id == collection_id
            )
        )
        collection = await session.get(DavCollection, collection_id)
        assert collection is not None
        assert collection.sync_seq == max_seq

    await engine.dispose()


async def test_occurrences_query(
    db_session: AsyncSession, runtime_settings: RuntimeSettings, frozen_clock: FrozenClock
) -> None:
    _user_id, calendar = await _user_and_calendar(db_session, runtime_settings)
    service = ResourceService(runtime_settings, frozen_clock)
    start_local = frozen_clock.now().astimezone(ZoneInfo("Asia/Shanghai")).replace(
        hour=9, minute=0, second=0, microsecond=0
    ) + timedelta(days=1)
    sample = SAMPLE.replace(
        b"20260907T090000", start_local.strftime("%Y%m%dT%H%M%S").encode()
    ).replace(
        b"20260907T100000",
        (start_local + timedelta(hours=1)).strftime("%Y%m%dT%H%M%S").encode(),
    )
    created = await service.put(
        db_session, collection_id=calendar.id, href=new_href(), raw_data=sample
    )
    start = frozen_clock.now()
    end = start + timedelta(days=45)
    rows = await service.events.list_occurrences(
        db_session, [calendar.id], start, end, default_tzid="Asia/Shanghai"
    )
    assert rows
    assert all(row.resource_id == created.resource_id for row in rows)


async def test_uid_conflict_and_tombstone_reuse(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    _user_id, calendar = await _user_and_calendar(db_session, runtime_settings)
    service = ResourceService(runtime_settings)
    href = new_href()
    created = await service.put(db_session, collection_id=calendar.id, href=href, raw_data=SAMPLE)
    with pytest.raises(ConflictError):
        await service.put(
            db_session,
            collection_id=calendar.id,
            href=new_href(),
            raw_data=SAMPLE,
        )
    await service.delete(db_session, resource_id=created.resource_id)
    restored = await service.put(db_session, collection_id=calendar.id, href=href, raw_data=SAMPLE)
    assert restored.created is True
    assert restored.resource_id == created.resource_id


async def test_resource_too_large(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    _user_id, calendar = await _user_and_calendar(db_session, runtime_settings)
    tight = replace(runtime_settings, dav=replace(runtime_settings.dav, max_resource_size=32))
    service = ResourceService(tight)
    with pytest.raises(ResourceTooLargeError):
        await service.put(db_session, collection_id=calendar.id, href=new_href(), raw_data=SAMPLE)


async def test_if_none_match_star(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    _user_id, calendar = await _user_and_calendar(db_session, runtime_settings)
    service = ResourceService(runtime_settings)
    href = new_href()
    await service.put(db_session, collection_id=calendar.id, href=href, raw_data=SAMPLE)
    with pytest.raises(PreconditionFailedError):
        await service.put(
            db_session,
            collection_id=calendar.id,
            href=href,
            raw_data=set_master_text(SAMPLE, "SUMMARY", "nope"),
            meta=WriteMeta(if_none_match="*"),
        )


async def test_contact_put_and_query(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, _calendar = await _user_and_calendar(db_session, runtime_settings)
    contacts = await db_session.scalar(
        select(DavCollection).where(
            DavCollection.user_id == user_id,
            DavCollection.slug == "contacts",
            DavCollection.deleted_at.is_(None),
        )
    )
    assert contacts is not None
    service = ResourceService(runtime_settings)
    created = await service.put(
        db_session,
        collection_id=contacts.id,
        href=new_href(addressbook=True),
        raw_data=SAMPLE_VCARD,
    )
    idx = await db_session.get(ContactIndex, created.resource_id)
    assert idx is not None
    assert idx.display_name == "Ada Lovelace"
    listed = await service.contacts.list_for_collection(db_session, contacts.id)
    assert [row.resource_id for row in listed] == [created.resource_id]


async def test_vtodo_via_task_service(
    db_session: AsyncSession, runtime_settings: RuntimeSettings, frozen_clock: FrozenClock
) -> None:
    previous = set_clock(frozen_clock)
    try:
        _user_id, calendar = await _user_and_calendar(db_session, runtime_settings)
        service = ResourceService(runtime_settings, frozen_clock)
        created = await service.put(
            db_session, collection_id=calendar.id, href=new_href(), raw_data=SAMPLE_VTODO
        )
        start = frozen_clock.now()
        end = start + timedelta(days=45)
        tasks = TaskService(service.events)
        rows = await tasks.list_occurrences(
            db_session, [calendar.id], start, end, default_tzid="Asia/Shanghai"
        )
        assert rows
        assert all(row.resource_id == created.resource_id for row in rows)
        events = await service.events.list_occurrences(
            db_session,
            [calendar.id],
            start,
            end,
            component_type=ComponentType.VEVENT,
            default_tzid="Asia/Shanghai",
        )
        assert all(row.resource_id != created.resource_id for row in events)
    finally:
        set_clock(previous)


async def _projection_snapshot(session: AsyncSession, resource_id: int) -> tuple[object, ...]:
    idx = await session.get(CalendarIndex, resource_id)
    assert idx is not None
    occ = list(
        (
            await session.scalars(
                select(CalendarOccurrence)
                .where(CalendarOccurrence.resource_id == resource_id)
                .order_by(CalendarOccurrence.instance_start)
            )
        ).all()
    )
    return (
        idx.summary,
        idx.description,
        idx.time_type,
        idx.tzid,
        idx.dtstart_utc,
        idx.dtend_utc,
        idx.is_all_day,
        idx.is_recurring,
        idx.has_alarms,
        tuple(
            (row.instance_start, row.instance_end, row.is_exception, row.is_cancelled)
            for row in occ
        ),
    )


async def test_after_commit_hook_not_run_inside_put(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    _user_id, calendar = await _user_and_calendar(db_session, runtime_settings)
    service = ResourceService(runtime_settings)
    fired: list[int] = []

    async def _hook() -> None:
        fired.append(1)

    service.register_after_commit(_hook)
    created = await service.put(
        db_session, collection_id=calendar.id, href=new_href(), raw_data=SAMPLE
    )
    assert created.idempotent is False
    assert fired == []
    await run_after_commit_hooks(db_session)
    assert fired == [1]


async def test_idempotent_put_does_not_queue_after_commit_hook(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    _user_id, calendar = await _user_and_calendar(db_session, runtime_settings)
    service = ResourceService(runtime_settings)
    fired: list[int] = []

    async def _hook() -> None:
        fired.append(1)

    service.register_after_commit(_hook)
    href = new_href()
    await service.put(db_session, collection_id=calendar.id, href=href, raw_data=SAMPLE)
    await run_after_commit_hooks(db_session)
    assert fired == [1]

    second = await service.put(db_session, collection_id=calendar.id, href=href, raw_data=SAMPLE)
    assert second.idempotent is True
    await run_after_commit_hooks(db_session)
    assert fired == [1]


async def test_delete_and_restore_queue_after_commit_hooks(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    _user_id, calendar = await _user_and_calendar(db_session, runtime_settings)
    service = ResourceService(runtime_settings)
    fired: list[int] = []

    async def _hook() -> None:
        fired.append(1)

    service.register_after_commit(_hook)
    created = await service.put(
        db_session, collection_id=calendar.id, href=new_href(), raw_data=SAMPLE
    )
    await run_after_commit_hooks(db_session)
    fired.clear()

    await service.delete(db_session, resource_id=created.resource_id)
    assert fired == []
    await run_after_commit_hooks(db_session)
    assert fired == [1]

    await service.restore(db_session, resource_id=created.resource_id)
    assert fired == [1]
    await run_after_commit_hooks(db_session)
    assert fired == [1, 1]


async def test_session_scope_runs_after_commit_hooks(
    integration_settings: Settings, runtime_settings: RuntimeSettings, migrated_database: None
) -> None:
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    service = ResourceService(runtime_settings)
    fired: list[int] = []

    async def _hook() -> None:
        fired.append(1)

    service.register_after_commit(_hook)

    async with session_scope(factory) as session:
        _user_id, calendar = await _user_and_calendar(session, runtime_settings)
        await service.put(
            session,
            collection_id=calendar.id,
            href=new_href(),
            raw_data=_event("after-commit-scope@meridian.test"),
        )
        assert fired == []

    assert fired == [1]
    await engine.dispose()


async def test_generated_collection_rejects_user_put(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, _calendar = await _user_and_calendar(db_session, runtime_settings)
    generated = await _generated_calendar(db_session, user_id)
    service = ResourceService(runtime_settings)
    with pytest.raises(ReadOnlyCollectionError):
        await service.put(
            db_session,
            collection_id=generated.id,
            href=new_href(),
            raw_data=SAMPLE_HIGHLIGHT,
        )


async def test_system_put_on_generated_skips_history(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, calendar = await _user_and_calendar(db_session, runtime_settings)
    generated = await _generated_calendar(db_session, user_id)
    service = ResourceService(runtime_settings)
    source = await service.put(
        db_session, collection_id=calendar.id, href=new_href(), raw_data=SAMPLE
    )
    href = new_href()
    created = await service.put(
        db_session,
        collection_id=generated.id,
        href=href,
        raw_data=SAMPLE_HIGHLIGHT,
        generated_from_id=source.resource_id,
        generated_kind=GeneratedKind.BIRTHDAY,
        meta=_system_meta(),
    )
    resource = await db_session.get(DavResource, created.resource_id)
    assert resource is not None
    assert resource.generated_from_id == source.resource_id
    assert resource.generated_kind == GeneratedKind.BIRTHDAY
    versions = await service.history.list_versions(db_session, created.resource_id)
    assert versions == []

    await service.put(
        db_session,
        collection_id=generated.id,
        href=href,
        raw_data=SAMPLE_HIGHLIGHT,
        generated_from_id=source.resource_id,
        generated_kind=GeneratedKind.ANNIVERSARY,
        meta=_system_meta(),
    )
    await db_session.refresh(resource)
    assert resource.generated_kind == GeneratedKind.ANNIVERSARY
    versions = await service.history.list_versions(db_session, created.resource_id)
    assert versions == []


async def test_system_hard_delete_on_generated(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, calendar = await _user_and_calendar(db_session, runtime_settings)
    generated = await _generated_calendar(db_session, user_id)
    service = ResourceService(runtime_settings)
    source = await service.put(
        db_session, collection_id=calendar.id, href=new_href(), raw_data=SAMPLE
    )
    href = new_href()
    created = await service.put(
        db_session,
        collection_id=generated.id,
        href=href,
        raw_data=SAMPLE_HIGHLIGHT,
        generated_from_id=source.resource_id,
        generated_kind=GeneratedKind.BIRTHDAY,
        meta=_system_meta(),
    )
    await db_session.refresh(generated)
    seq_before = generated.sync_seq

    await service.delete(
        db_session, resource_id=created.resource_id, meta=_system_meta(), hard=True
    )
    assert await db_session.get(DavResource, created.resource_id) is None
    await db_session.refresh(generated)
    assert generated.sync_seq == seq_before + 1
    change = await db_session.scalar(
        select(CollectionChange).where(
            CollectionChange.collection_id == generated.id,
            CollectionChange.change_type == JournalChangeType.DELETE,
            CollectionChange.href == href,
        )
    )
    assert change is not None


async def test_user_hard_delete_on_local_rejected(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    _user_id, calendar = await _user_and_calendar(db_session, runtime_settings)
    service = ResourceService(runtime_settings)
    created = await service.put(
        db_session, collection_id=calendar.id, href=new_href(), raw_data=SAMPLE
    )
    with pytest.raises(PermissionDeniedError):
        await service.delete(db_session, resource_id=created.resource_id, hard=True)
    resource = await db_session.get(DavResource, created.resource_id)
    assert resource is not None
    assert resource.deleted_at is None


async def test_external_sync_put_persists_and_writes_history(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, _calendar = await _user_and_calendar(db_session, runtime_settings)
    source = await _external_source(db_session, user_id)
    external = await _external_calendar(db_session, user_id)
    service = ResourceService(runtime_settings)
    href = new_href()
    created = await service.put(
        db_session,
        collection_id=external.id,
        href=href,
        raw_data=SAMPLE,
        external_source_id=source.id,
        external_href="https://cal.example.test/events/1.ics",
        external_etag='"v1"',
        meta=_sync_meta(source.id),
    )
    resource = await db_session.get(DavResource, created.resource_id)
    assert resource is not None
    assert resource.source_type == SourceType.EXTERNAL
    assert resource.external_source_id == source.id
    assert resource.external_href == "https://cal.example.test/events/1.ics"
    assert resource.external_etag == '"v1"'
    versions = await service.history.list_versions(db_session, created.resource_id)
    assert len(versions) == 1
    assert versions[0].actor_type == ActorType.EXTERNAL
    assert versions[0].source == ChangeSource.SYNC


async def test_external_collection_rejects_user_put(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, _calendar = await _user_and_calendar(db_session, runtime_settings)
    external = await _external_calendar(db_session, user_id)
    service = ResourceService(runtime_settings)
    with pytest.raises(ReadOnlyCollectionError):
        await service.put(
            db_session,
            collection_id=external.id,
            href=new_href(),
            raw_data=SAMPLE,
        )


async def test_external_sync_put_idempotent_when_external_fields_match(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, _calendar = await _user_and_calendar(db_session, runtime_settings)
    source = await _external_source(db_session, user_id)
    external = await _external_calendar(db_session, user_id)
    service = ResourceService(runtime_settings)
    href = new_href()
    meta = _sync_meta(source.id)
    first = await service.put(
        db_session,
        collection_id=external.id,
        href=href,
        raw_data=SAMPLE,
        external_source_id=source.id,
        external_href="https://cal.example.test/events/1.ics",
        external_etag='"v1"',
        meta=meta,
    )
    await db_session.refresh(external)
    seq_after_first = external.sync_seq
    second = await service.put(
        db_session,
        collection_id=external.id,
        href=href,
        raw_data=SAMPLE,
        external_source_id=source.id,
        external_href="https://cal.example.test/events/1.ics",
        external_etag='"v1"',
        meta=meta,
    )
    assert second.idempotent is True
    assert second.sync_seq is None
    await db_session.refresh(external)
    assert external.sync_seq == seq_after_first
    versions = await service.history.list_versions(db_session, first.resource_id)
    assert len(versions) == 1


async def test_external_sync_put_persists_etag_only_change(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, _calendar = await _user_and_calendar(db_session, runtime_settings)
    source = await _external_source(db_session, user_id)
    external = await _external_calendar(db_session, user_id)
    service = ResourceService(runtime_settings)
    href = new_href()
    first = await service.put(
        db_session,
        collection_id=external.id,
        href=href,
        raw_data=SAMPLE,
        external_source_id=source.id,
        external_href="https://cal.example.test/events/1.ics",
        external_etag='"v1"',
        meta=_sync_meta(source.id),
    )
    await db_session.refresh(external)
    seq_after_first = external.sync_seq
    second = await service.put(
        db_session,
        collection_id=external.id,
        href=href,
        raw_data=SAMPLE,
        external_source_id=source.id,
        external_href="https://cal.example.test/events/1.ics",
        external_etag='"v2"',
        meta=_sync_meta(source.id),
    )
    assert second.idempotent is False
    assert second.sync_seq == seq_after_first + 1
    resource = await db_session.get(DavResource, first.resource_id)
    assert resource is not None
    assert resource.external_etag == '"v2"'
    versions = await service.history.list_versions(db_session, first.resource_id)
    assert len(versions) == 2


async def test_external_sync_delete_soft_only(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, _calendar = await _user_and_calendar(db_session, runtime_settings)
    source = await _external_source(db_session, user_id)
    external = await _external_calendar(db_session, user_id)
    service = ResourceService(runtime_settings)
    meta = _sync_meta(source.id)
    created = await service.put(
        db_session,
        collection_id=external.id,
        href=new_href(),
        raw_data=SAMPLE,
        external_source_id=source.id,
        external_href="https://cal.example.test/events/1.ics",
        external_etag='"v1"',
        meta=meta,
    )
    with pytest.raises(PermissionDeniedError):
        await service.delete(db_session, resource_id=created.resource_id, meta=meta, hard=True)
    still_live = await db_session.get(DavResource, created.resource_id)
    assert still_live is not None
    assert still_live.deleted_at is None

    await service.delete(db_session, resource_id=created.resource_id, meta=meta)
    resource = await db_session.get(DavResource, created.resource_id)
    assert resource is not None
    assert resource.deleted_at is not None


async def test_external_collection_rejects_dav_put(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, _calendar = await _user_and_calendar(db_session, runtime_settings)
    external = await _external_calendar(db_session, user_id)
    service = ResourceService(runtime_settings)
    with pytest.raises(ReadOnlyCollectionError):
        await service.put(
            db_session,
            collection_id=external.id,
            href=new_href(),
            raw_data=SAMPLE,
            meta=WriteMeta(actor_type=ActorType.USER, source=ChangeSource.DAV),
        )
