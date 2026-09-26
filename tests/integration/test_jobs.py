"""后台任务：occurrence 窗口滚动与保留策略清理。"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from meridian.core.clock import FrozenClock
from meridian.core.config import Settings
from meridian.core.errors import InvalidJobError, InvalidSyncTokenError
from meridian.core.ids import new_href
from meridian.core.job_registry import JOBS
from meridian.db.models.audit import AuditLog
from meridian.db.models.calendar_index import CalendarIndex, CalendarOccurrence
from meridian.db.models.collection import DavCollection
from meridian.db.models.jobs import JobQueueItem, JobRun
from meridian.db.models.resource import DavResource
from meridian.db.models.sync import CollectionChange
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.db.types import ActorType
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.jobs.service import JobService
from meridian.domain.maintenance.service import CleanupService
from meridian.domain.resources.service import ResourceService
from meridian.domain.sync_journal.service import SyncJournalService
from meridian.domain.users.service import UserService
from meridian.jobs.context import JobContext
from meridian.jobs.tasks.occurrence_window import run as run_occurrence_window_job
from meridian.jobs.tasks.occurrence_window import run_occurrence_window
from meridian.jobs.tasks.reindex import run as run_reindex
from meridian.main import create_app
from tests.conftest import TEST_USER_TZID

pytestmark = pytest.mark.integration

SAMPLE_RECURRING = b"""BEGIN:VCALENDAR
PRODID:-//Meridian//jobs-test//EN
VERSION:2.0
BEGIN:VEVENT
UID:jobs-rrule@meridian.test
DTSTART;TZID=Asia/Shanghai:20260907T090000
DTEND;TZID=Asia/Shanghai:20260907T100000
SUMMARY:occurrence window
RRULE:FREQ=WEEKLY;COUNT=8
END:VEVENT
END:VCALENDAR
"""

SAMPLE_ONCE = b"""BEGIN:VCALENDAR
PRODID:-//Meridian//jobs-test//EN
VERSION:2.0
BEGIN:VEVENT
UID:jobs-once@meridian.test
DTSTART:20260901T010000Z
DTEND:20260901T020000Z
SUMMARY:live
END:VEVENT
END:VCALENDAR
"""


async def _user_and_calendar(
    session: AsyncSession, runtime: RuntimeSettings
) -> tuple[int, DavCollection]:
    name = f"jobs-{uuid.uuid4().hex[:12]}"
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


_HIGH_PRIORITY = 10_000
_WORKER_ID = "jobs-test"


def _event(uid: str, summary: str = "s") -> bytes:
    return (
        "BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VEVENT\n"
        f"UID:{uid}\nDTSTART:20260901T010000Z\nDTEND:20260901T020000Z\n"
        f"SUMMARY:{summary}\nEND:VEVENT\nEND:VCALENDAR\n"
    ).encode()


def _recurring(uid: str) -> bytes:
    return SAMPLE_RECURRING.replace(b"jobs-rrule@meridian.test", uid.encode())


async def _purge_jobs(factory: async_sessionmaker[AsyncSession], *names: str) -> None:
    async with session_scope(factory) as session:
        await session.execute(delete(JobRun).where(JobRun.job_name.in_(names)))
        await session.execute(delete(JobQueueItem).where(JobQueueItem.job_name.in_(names)))


async def _clear_projections(session: AsyncSession, *resource_ids: int) -> None:
    await session.execute(
        delete(CalendarOccurrence).where(CalendarOccurrence.resource_id.in_(resource_ids))
    )
    await session.execute(delete(CalendarIndex).where(CalendarIndex.resource_id.in_(resource_ids)))


async def _claim_context(
    factory: async_sessionmaker[AsyncSession],
    name: str,
    payload: Mapping[str, object] | None = None,
) -> JobContext:
    async with session_scope(factory) as session:
        item = await JobService().enqueue(
            session,
            name,
            payload=dict(payload) if payload is not None else None,
            priority=_HIGH_PRIORITY,
            dedupe_key=f"{name}-{uuid.uuid4().hex}",
        )
        queue_id = item.id
        claimed = await JobService().claim(session, worker_id=_WORKER_ID)
        assert claimed is not None
        claimed_item, run = claimed
        assert claimed_item.id == queue_id
        return JobContext(
            factory=factory,
            run_id=run.id,
            queue_id=claimed_item.id,
            worker_id=_WORKER_ID,
            job_name=name,
            payload=dict(claimed_item.payload),
            descriptor=JOBS.get(name),
        )


async def _put_event(
    session: AsyncSession,
    runtime: RuntimeSettings,
    collection_id: int,
    uid: str,
    raw_data: bytes | None = None,
) -> int:
    created = await ResourceService(runtime).put(
        session,
        collection_id=collection_id,
        href=new_href(),
        raw_data=raw_data if raw_data is not None else _event(uid),
    )
    return created.resource_id


async def test_cleanup_raises_min_valid_seq_and_deletes_old_changes(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    frozen_clock: FrozenClock,
) -> None:
    _user_id, calendar = await _user_and_calendar(db_session, runtime_settings)
    service = ResourceService(runtime_settings, clock=frozen_clock)
    await service.put(
        db_session,
        collection_id=calendar.id,
        href=new_href(),
        raw_data=_event("jobs-journal@meridian.test"),
    )
    await db_session.refresh(calendar)
    assert calendar.sync_seq == 1
    assert calendar.min_valid_seq == 0
    collection_id = calendar.id

    await db_session.execute(
        update(CollectionChange)
        .where(CollectionChange.collection_id == collection_id)
        .values(changed_at=frozen_clock.now() - timedelta(days=1))
    )
    await db_session.flush()

    stats = await CleanupService(clock=frozen_clock).purge(
        db_session,
        now=frozen_clock.now(),
        journal_days=0,
        tombstone_days=90,
        audit_log_days=180,
    )
    assert stats.journal_deleted == 1
    assert stats.collections_raised == 1

    remaining = await db_session.scalar(
        select(func.count())
        .select_from(CollectionChange)
        .where(CollectionChange.collection_id == collection_id)
    )
    assert remaining == 0
    cleaned = await db_session.get(DavCollection, collection_id)
    assert cleaned is not None
    assert cleaned.min_valid_seq == 1

    journal = SyncJournalService(clock=frozen_clock)
    with pytest.raises(InvalidSyncTokenError):
        journal.decode(journal.encode(cleaned.id, 0), cleaned)


async def test_cleanup_hard_deletes_old_tombstones_and_keeps_live_rows(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    frozen_clock: FrozenClock,
) -> None:
    _user_id, calendar = await _user_and_calendar(db_session, runtime_settings)
    service = ResourceService(runtime_settings, clock=frozen_clock)
    doomed = await service.put(
        db_session,
        collection_id=calendar.id,
        href=new_href(),
        raw_data=_event("jobs-tombstone@meridian.test"),
    )
    live = await service.put(
        db_session,
        collection_id=calendar.id,
        href=new_href(),
        raw_data=SAMPLE_ONCE,
    )
    await service.delete(db_session, resource_id=doomed.resource_id)

    resource = await db_session.get(DavResource, doomed.resource_id)
    assert resource is not None
    assert resource.deleted_at is not None
    resource.deleted_at = frozen_clock.now() - timedelta(days=1)
    await db_session.flush()

    stats = await CleanupService(clock=frozen_clock).purge(
        db_session,
        now=frozen_clock.now(),
        journal_days=90,
        tombstone_days=0,
        audit_log_days=180,
    )
    assert stats.tombstones_deleted == 1

    assert await db_session.get(DavResource, doomed.resource_id) is None
    kept = await db_session.get(DavResource, live.resource_id)
    assert kept is not None
    assert kept.deleted_at is None
    assert kept.raw_data


async def test_occurrence_window_rebuilds_recurring_put(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
) -> None:
    _user_id, calendar = await _user_and_calendar(db_session, runtime_settings)
    service = ResourceService(runtime_settings)
    created = await service.put(
        db_session,
        collection_id=calendar.id,
        href=new_href(),
        raw_data=SAMPLE_RECURRING,
    )
    before = await db_session.scalar(
        select(func.count())
        .select_from(CalendarOccurrence)
        .where(CalendarOccurrence.resource_id == created.resource_id)
    )
    assert before and before >= 1

    rebuilt = await run_occurrence_window(db_session, runtime_settings)
    assert rebuilt >= 1
    after = await db_session.scalar(
        select(func.count())
        .select_from(CalendarOccurrence)
        .where(CalendarOccurrence.resource_id == created.resource_id)
    )
    assert after == before


def test_create_app_does_not_start_scheduler_when_disabled(
    integration_settings: Settings, migrated_database: None
) -> None:
    del migrated_database
    assert integration_settings.scheduler_enabled is False
    app = create_app(integration_settings)
    with TestClient(app) as _client:
        assert getattr(app.state, "scheduler", None) is None
        assert getattr(app.state, "job_worker", None) is None


async def test_cleanup_deletes_old_audit_log_and_writes_jobs_cleanup_row(
    db_session: AsyncSession,
    frozen_clock: FrozenClock,
) -> None:
    old = AuditLog(
        user_id=None,
        actor_type=ActorType.USER,
        action="old",
        detail={},
        created_at=frozen_clock.now() - timedelta(days=1),
    )
    db_session.add(old)
    await db_session.flush()
    old_id = old.id

    stats = await CleanupService(clock=frozen_clock).purge(
        db_session,
        now=frozen_clock.now(),
        audit_log_days=0,
        journal_days=90,
        tombstone_days=90,
    )
    assert stats.audit_deleted >= 1
    assert await db_session.get(AuditLog, old_id) is None

    row = await db_session.scalar(
        select(AuditLog).where(
            AuditLog.action == "jobs.cleanup",
            AuditLog.created_at == frozen_clock.now(),
        )
    )
    assert row is not None
    assert row.target_type == "maintenance"
    assert row.source == "job"
    assert row.actor_type == ActorType.SYSTEM
    assert row.user_id is None
    for key in (
        "journal_deleted",
        "tombstones_deleted",
        "versions_trimmed",
        "audit_deleted",
        "dav_debug_log_deleted",
        "client_stats_deleted",
        "sync_run_history_deleted",
        "error_log_deleted",
    ):
        assert isinstance(row.detail[key], int)


async def test_reindex_slug_covers_all_users(
    integration_settings: Settings,
    migrated_database: None,
    runtime_settings: RuntimeSettings,
) -> None:
    del migrated_database
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    try:
        await _purge_jobs(factory, "system.reindex")
        async with session_scope(factory) as session:
            _user_a, calendar_a = await _user_and_calendar(session, runtime_settings)
            _user_b, calendar_b = await _user_and_calendar(session, runtime_settings)
            token = uuid.uuid4().hex
            res_a = await _put_event(
                session, runtime_settings, calendar_a.id, f"reindex-a-{token}@meridian.test"
            )
            res_b = await _put_event(
                session, runtime_settings, calendar_b.id, f"reindex-b-{token}@meridian.test"
            )
            await _clear_projections(session, res_a, res_b)
            assert await session.get(CalendarIndex, res_a) is None
            assert await session.get(CalendarIndex, res_b) is None

        ctx = await _claim_context(factory, "system.reindex", {"slug": "calendar"})
        await run_reindex(ctx)

        async with session_scope(factory) as session:
            assert await session.get(CalendarIndex, res_a) is not None
            assert await session.get(CalendarIndex, res_b) is not None
            run = await JobService().get_run(session, ctx.run_id)
            total = run.progress.get("total")
            assert isinstance(total, int)
            assert run.progress.get("done") == total
            assert total >= 2
    finally:
        await _purge_jobs(factory, "system.reindex")
        await engine.dispose()


async def test_reindex_collection_id_scopes_to_one_collection(
    integration_settings: Settings,
    migrated_database: None,
    runtime_settings: RuntimeSettings,
) -> None:
    del migrated_database
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    try:
        await _purge_jobs(factory, "system.reindex")
        async with session_scope(factory) as session:
            _user_a, calendar_a = await _user_and_calendar(session, runtime_settings)
            _user_b, calendar_b = await _user_and_calendar(session, runtime_settings)
            token = uuid.uuid4().hex
            res_a = await _put_event(
                session, runtime_settings, calendar_a.id, f"reindex-ca-{token}@meridian.test"
            )
            res_b = await _put_event(
                session, runtime_settings, calendar_b.id, f"reindex-cb-{token}@meridian.test"
            )
            collection_id = calendar_a.id
            await _clear_projections(session, res_a, res_b)

        ctx = await _claim_context(factory, "system.reindex", {"collection_id": collection_id})
        await run_reindex(ctx)

        async with session_scope(factory) as session:
            assert await session.get(CalendarIndex, res_a) is not None
            assert await session.get(CalendarIndex, res_b) is None
            run = await JobService().get_run(session, ctx.run_id)
            assert run.progress.get("done") == 1
            assert run.progress.get("total") == 1
            assert run.checkpoint is not None
            assert run.checkpoint.get("collection_id") == collection_id
    finally:
        await _purge_jobs(factory, "system.reindex")
        await engine.dispose()


async def test_reindex_slug_with_user_id_scopes_to_one_user(
    integration_settings: Settings,
    migrated_database: None,
    runtime_settings: RuntimeSettings,
) -> None:
    del migrated_database
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    try:
        await _purge_jobs(factory, "system.reindex")
        async with session_scope(factory) as session:
            user_a, calendar_a = await _user_and_calendar(session, runtime_settings)
            _user_b, calendar_b = await _user_and_calendar(session, runtime_settings)
            token = uuid.uuid4().hex
            res_a = await _put_event(
                session, runtime_settings, calendar_a.id, f"reindex-ua-{token}@meridian.test"
            )
            res_b = await _put_event(
                session, runtime_settings, calendar_b.id, f"reindex-ub-{token}@meridian.test"
            )
            await _clear_projections(session, res_a, res_b)

        ctx = await _claim_context(
            factory,
            "system.reindex",
            {"slug": "calendar", "user_id": user_a},
        )
        await run_reindex(ctx)

        async with session_scope(factory) as session:
            assert await session.get(CalendarIndex, res_a) is not None
            assert await session.get(CalendarIndex, res_b) is None
            run = await JobService().get_run(session, ctx.run_id)
            assert run.progress.get("done") == 1
            assert run.progress.get("total") == 1
    finally:
        await _purge_jobs(factory, "system.reindex")
        await engine.dispose()


async def test_reindex_user_id_without_slug_raises(
    integration_settings: Settings,
    migrated_database: None,
) -> None:
    del migrated_database
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    try:
        await _purge_jobs(factory, "system.reindex")
        ctx = await _claim_context(factory, "system.reindex", {"user_id": 1})
        with pytest.raises(InvalidJobError, match="user_id"):
            await run_reindex(ctx)
    finally:
        await _purge_jobs(factory, "system.reindex")
        await engine.dispose()


async def test_occurrence_window_job_reports_progress(
    integration_settings: Settings,
    migrated_database: None,
    runtime_settings: RuntimeSettings,
) -> None:
    del migrated_database
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    try:
        await _purge_jobs(factory, "occurrence_window")
        async with session_scope(factory) as session:
            _user_id, calendar = await _user_and_calendar(session, runtime_settings)
            uid = f"ow-progress-{uuid.uuid4().hex}@meridian.test"
            resource_id = await _put_event(
                session,
                runtime_settings,
                calendar.id,
                uid,
                raw_data=_recurring(uid),
            )

        ctx = await _claim_context(factory, "occurrence_window")
        await run_occurrence_window_job(ctx)

        async with session_scope(factory) as session:
            run = await JobService().get_run(session, ctx.run_id)
            done = run.progress.get("done")
            total = run.progress.get("total")
            assert isinstance(done, int)
            assert isinstance(total, int)
            assert done == total
            assert total >= 1
            assert run.checkpoint is not None
            assert isinstance(run.checkpoint.get("after_id"), int)
            occ = await session.scalar(
                select(func.count())
                .select_from(CalendarOccurrence)
                .where(CalendarOccurrence.resource_id == resource_id)
            )
            assert occ and occ >= 1
    finally:
        await _purge_jobs(factory, "occurrence_window")
        await engine.dispose()


async def test_occurrence_window_job_stops_after_cancel(
    integration_settings: Settings,
    migrated_database: None,
    runtime_settings: RuntimeSettings,
) -> None:
    del migrated_database
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    try:
        await _purge_jobs(factory, "occurrence_window")
        async with session_scope(factory) as session:
            _user_id, calendar = await _user_and_calendar(session, runtime_settings)
            uid_a = f"ow-cancel-a-{uuid.uuid4().hex}@meridian.test"
            uid_b = f"ow-cancel-b-{uuid.uuid4().hex}@meridian.test"
            await _put_event(
                session, runtime_settings, calendar.id, uid_a, raw_data=_recurring(uid_a)
            )
            await _put_event(
                session, runtime_settings, calendar.id, uid_b, raw_data=_recurring(uid_b)
            )

        ctx = await _claim_context(factory, "occurrence_window")
        async with session_scope(factory) as session:
            await JobService().request_cancel(session, ctx.queue_id)
        await run_occurrence_window_job(ctx)

        async with session_scope(factory) as session:
            run = await JobService().get_run(session, ctx.run_id)
            assert run.checkpoint is not None
            assert isinstance(run.checkpoint.get("after_id"), int)
            assert run.checkpoint.get("done") == 1
    finally:
        await _purge_jobs(factory, "occurrence_window")
        await engine.dispose()
