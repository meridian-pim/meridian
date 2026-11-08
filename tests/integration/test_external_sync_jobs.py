"""外部同步调度与 per-source worker。"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from datetime import timedelta

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import meridian.jobs.tasks  # noqa: F401
from meridian.core.clock import FrozenClock, get_clock, reset_clock, set_clock
from meridian.core.config import Settings
from meridian.core.errors import InvalidJobError
from meridian.core.job_registry import JOBS
from meridian.db.models.external import ExternalSource
from meridian.db.models.jobs import JobQueueItem, JobRun
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.db.types import JobState, JobTrigger
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.external_sources.service import ExternalSourceService
from meridian.domain.jobs.service import JobService
from meridian.domain.users.service import UserService
from meridian.jobs.context import JobContext
from meridian.jobs.tasks.external_sync import run as run_external_sync
from meridian.jobs.tasks.external_sync_dispatch import run as run_dispatch_job
from meridian.sync.engine import SyncEngine, SyncRunResult
from tests.conftest import TEST_USER_TZID

pytestmark = pytest.mark.integration

_HIGH_PRIORITY = 10_000
_WORKER_ID = "external-sync-jobs-test"
_JOBS = ("external_sync", "external_sync.dispatch")


async def _purge_jobs(factory: async_sessionmaker[AsyncSession], *names: str) -> None:
    async with session_scope(factory) as session:
        await session.execute(delete(JobRun).where(JobRun.job_name.in_(names)))
        await session.execute(delete(JobQueueItem).where(JobQueueItem.job_name.in_(names)))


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


async def _create_source(
    session: AsyncSession,
    runtime: RuntimeSettings,
    app_secret: str,
) -> int:
    user = await UserService().create_user(
        session,
        username=f"sync-{uuid.uuid4().hex[:12]}",
        password="pw",
        tzid=TEST_USER_TZID,
        runtime=runtime,
    )
    view = await ExternalSourceService().create(
        session,
        user_id=user.id,
        name="School",
        base_url=f"https://cal.example/{uuid.uuid4().hex}/dav/",
        username="dav-user",
        password="caldav-pw",
        runtime=runtime,
        app_secret=app_secret,
    )
    return view.id


async def _disable_source(factory: async_sessionmaker[AsyncSession], source_id: int) -> None:
    async with session_scope(factory) as session:
        row = await session.get(ExternalSource, source_id)
        if row is not None:
            row.enabled = False


async def _queued_sync(
    factory: async_sessionmaker[AsyncSession], source_id: int
) -> JobQueueItem | None:
    async with session_scope(factory) as session:
        item = await session.scalar(
            select(JobQueueItem).where(JobQueueItem.dedupe_key == f"external_sync:{source_id}")
        )
    if item is None:
        return None
    assert isinstance(item, JobQueueItem)
    return item


def _ok_result(
    source_id: int, *, more_pending: bool = False, error: str | None = None
) -> SyncRunResult:
    return SyncRunResult(
        source_id=source_id,
        more_pending=more_pending,
        resources_written=0,
        resources_deleted=0,
        bytes_fetched=0,
        skipped_malformed=0,
        error=error,
    )


async def test_dispatch_staggers_first_sync(
    integration_settings: Settings,
    migrated_database: None,
    runtime_settings: RuntimeSettings,
    frozen_clock: FrozenClock,
) -> None:
    del migrated_database
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    source_id: int | None = None
    set_clock(frozen_clock)
    try:
        await _purge_jobs(factory, *_JOBS)
        async with session_scope(factory) as session:
            source_id = await _create_source(
                session, runtime_settings, integration_settings.app_secret
            )
        ctx = await _claim_context(factory, "external_sync.dispatch")
        await run_dispatch_job(ctx)
        item = await _queued_sync(factory, source_id)
        assert item is not None
        assert item.job_name == "external_sync"
        assert item.payload.get("source_id") == source_id
        assert item.dedupe_key == f"external_sync:{source_id}"
        assert item.enqueued_by == "cron"
        stagger = runtime_settings.sync.startup_stagger_seconds
        assert stagger == 300
        expected = get_clock().now() + timedelta(seconds=source_id % stagger)
        assert item.run_after == expected
    finally:
        reset_clock()
        if source_id is not None:
            await _disable_source(factory, source_id)
        await _purge_jobs(factory, *_JOBS)
        await engine.dispose()


async def test_dispatch_due_source_run_after_now(
    integration_settings: Settings,
    migrated_database: None,
    runtime_settings: RuntimeSettings,
    frozen_clock: FrozenClock,
) -> None:
    del migrated_database
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    source_id: int | None = None
    set_clock(frozen_clock)
    try:
        await _purge_jobs(factory, *_JOBS)
        async with session_scope(factory) as session:
            source_id = await _create_source(
                session, runtime_settings, integration_settings.app_secret
            )
            row = await session.get(ExternalSource, source_id)
            assert row is not None
            row.last_sync_at = get_clock().now() - timedelta(days=7)
        ctx = await _claim_context(factory, "external_sync.dispatch")
        await run_dispatch_job(ctx)
        item = await _queued_sync(factory, source_id)
        assert item is not None
        assert item.payload.get("source_id") == source_id
        assert item.dedupe_key == f"external_sync:{source_id}"
        assert item.run_after == get_clock().now()
    finally:
        reset_clock()
        if source_id is not None:
            await _disable_source(factory, source_id)
        await _purge_jobs(factory, *_JOBS)
        await engine.dispose()


async def test_external_sync_worker_monkeypatched(
    integration_settings: Settings,
    migrated_database: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del migrated_database
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)

    async def fake_sync(_self: SyncEngine, source_id: int, *, force: bool) -> SyncRunResult:
        assert force is False
        return _ok_result(source_id)

    monkeypatch.setattr(SyncEngine, "sync_source", fake_sync)
    try:
        await _purge_jobs(factory, *_JOBS)
        ctx = await _claim_context(factory, "external_sync", {"source_id": 42})
        await run_external_sync(ctx)
        async with session_scope(factory) as session:
            run = await JobService().get_run(session, ctx.run_id)
            assert run.progress.get("done") == 1
            assert run.progress.get("total") == 1
        follow_up = await _queued_sync(factory, 42)
        assert follow_up is None
    finally:
        await _purge_jobs(factory, *_JOBS)
        await engine.dispose()


async def test_external_sync_worker_remote_error_does_not_raise(
    integration_settings: Settings,
    migrated_database: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del migrated_database
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)

    async def fake_sync(_self: SyncEngine, source_id: int, *, force: bool) -> SyncRunResult:
        assert force is False
        return _ok_result(source_id, error="caldav 503")

    monkeypatch.setattr(SyncEngine, "sync_source", fake_sync)
    try:
        await _purge_jobs(factory, *_JOBS)
        ctx = await _claim_context(factory, "external_sync", {"source_id": "7"})
        await run_external_sync(ctx)
    finally:
        await _purge_jobs(factory, *_JOBS)
        await engine.dispose()


async def test_external_sync_worker_more_pending_reenqueues(
    integration_settings: Settings,
    migrated_database: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del migrated_database
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)

    async def fake_sync(_self: SyncEngine, source_id: int, *, force: bool) -> SyncRunResult:
        assert force is False
        return _ok_result(source_id, more_pending=True)

    monkeypatch.setattr(SyncEngine, "sync_source", fake_sync)
    try:
        await _purge_jobs(factory, *_JOBS)
        ctx = await _claim_context(factory, "external_sync", {"source_id": 99})
        await run_external_sync(ctx)
        item = await _queued_sync(factory, 99)
        assert item is not None
        assert item.job_name == "external_sync"
        assert item.state == JobState.PENDING
        assert item.enqueued_by == "sync"
        assert item.payload.get("source_id") == 99
        assert item.payload.get("_trigger") == JobTrigger.RETRY
    finally:
        await _purge_jobs(factory, *_JOBS)
        await engine.dispose()


async def test_external_sync_rejects_bool_source_id(
    integration_settings: Settings,
    migrated_database: None,
) -> None:
    del migrated_database
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    try:
        await _purge_jobs(factory, *_JOBS)
        ctx = await _claim_context(factory, "external_sync", {"source_id": True})
        with pytest.raises(InvalidJobError, match="source_id"):
            await run_external_sync(ctx)
    finally:
        await _purge_jobs(factory, *_JOBS)
        await engine.dispose()
