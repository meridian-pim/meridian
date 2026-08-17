"""任务平台：去重、领取、退避、取消、僵尸回收。"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import replace
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import meridian.jobs.tasks  # noqa: F401
from meridian.core.clock import FrozenClock, reset_clock, set_clock
from meridian.core.config import Settings
from meridian.core.errors import UnknownJobError
from meridian.core.job_registry import JOBS, JobDescriptor, register
from meridian.db.models.jobs import JobQueueItem, JobRun
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.db.types import JobRunStatus, JobState
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.app_settings.service import cached_snapshot, prime_snapshot_cache
from meridian.domain.jobs.service import JobService
from meridian.jobs.context import JobContext
from meridian.jobs.handlers import register_handler
from meridian.jobs.runtime import JobWorker
from meridian.jobs.scheduler import create_scheduler

pytestmark = pytest.mark.integration

PROBE_JOB = "test.platform_probe"
FAIL_JOB = "test.platform_fail"
CANCEL_JOB = "test.platform_cancel"
_HIGH_PRIORITY = 10_000


async def _fail_handler(_ctx: JobContext) -> None:
    raise RuntimeError("platform fail")


async def _cancel_handler(ctx: JobContext) -> None:
    await ctx.checkpoint({"n": 1})
    while not await ctx.should_cancel():  # noqa: ASYNC110
        await asyncio.sleep(0.05)


def _ensure_test_jobs() -> None:
    try:
        JOBS.get(PROBE_JOB)
    except UnknownJobError:
        register(
            JobDescriptor(
                name=PROBE_JOB,
                title="platform probe",
                description="hidden service-level probe",
                hidden=True,
            )
        )
    try:
        JOBS.get(FAIL_JOB)
    except UnknownJobError:
        register(
            JobDescriptor(
                name=FAIL_JOB,
                title="platform fail",
                description="hidden failing job",
                max_attempts=3,
                backoff_seconds=(1, 2, 3),
                hidden=True,
            )
        )
    register_handler(FAIL_JOB, _fail_handler)
    try:
        JOBS.get(CANCEL_JOB)
    except UnknownJobError:
        register(
            JobDescriptor(
                name=CANCEL_JOB,
                title="platform cancel",
                description="hidden cancellable job",
                resumable=True,
                hidden=True,
            )
        )
    register_handler(CANCEL_JOB, _cancel_handler)


_ensure_test_jobs()


def _worker_settings(integration_settings: Settings) -> Settings:
    boot = Settings(
        database_url=integration_settings.database_url,
        app_secret=integration_settings.app_secret,
        scheduler_enabled=True,
        log_format="console",
        log_level="WARNING",
    )
    assert boot.scheduler_enabled is True
    return boot


async def _purge_jobs(factory: async_sessionmaker[AsyncSession], *names: str) -> None:
    async with session_scope(factory) as session:
        await session.execute(delete(JobRun).where(JobRun.job_name.in_(names)))
        await session.execute(delete(JobQueueItem).where(JobQueueItem.job_name.in_(names)))


async def _wait_run(
    factory: async_sessionmaker[AsyncSession],
    *,
    queue_id: int,
    status: str,
    seconds: float,
) -> JobRun:
    seen: list[str] = []
    try:
        async with asyncio.timeout(seconds):
            for _ in range(10_000):
                async with session_scope(factory) as session:
                    runs = await JobService().list_runs(session, queue_id=queue_id, limit=10)
                    seen = [run.status for run in runs]
                    for run in runs:
                        if run.status == status:
                            return run
                await asyncio.sleep(0.05)
    except TimeoutError:
        pass
    raise AssertionError(
        f"queue {queue_id} had no run with status {status!r} within {seconds}s; saw {seen}"
    )


async def test_dedupe_returns_same_pending_row(db_session: AsyncSession) -> None:
    svc = JobService()
    key = f"dedupe-{uuid.uuid4().hex}"
    first = await svc.enqueue(db_session, PROBE_JOB, dedupe_key=key, priority=_HIGH_PRIORITY)
    second = await svc.enqueue(db_session, PROBE_JOB, dedupe_key=key, payload={"ignored": True})
    assert first.id == second.id
    count = await db_session.scalar(
        select(func.count()).select_from(JobQueueItem).where(JobQueueItem.dedupe_key == key)
    )
    assert count == 1
    assert first.state == JobState.PENDING


async def test_claim_and_complete_marks_done(db_session: AsyncSession) -> None:
    svc = JobService()
    item = await svc.enqueue(
        db_session,
        PROBE_JOB,
        dedupe_key=f"complete-{uuid.uuid4().hex}",
        priority=_HIGH_PRIORITY,
    )
    claimed = await svc.claim(db_session, worker_id="t")
    assert claimed is not None
    item, run = claimed
    assert item.job_name == PROBE_JOB
    assert item.state == JobState.RUNNING
    assert run.status == JobRunStatus.RUNNING
    assert run.worker_id == "t"
    await svc.complete(db_session, item, run, stats={"ok": True})
    assert item.state == JobState.DONE
    assert run.status == JobRunStatus.SUCCEEDED
    assert run.stats == {"ok": True}


async def test_fail_retries_with_backoff_then_marks_failed(db_session: AsyncSession) -> None:
    clock = FrozenClock(datetime(2026, 8, 18, 4, 0, tzinfo=ZoneInfo("UTC")))
    set_clock(clock)
    svc = JobService()
    descriptor = JOBS.get(FAIL_JOB)
    try:
        await svc.enqueue(
            db_session,
            FAIL_JOB,
            max_attempts=3,
            priority=_HIGH_PRIORITY,
            dedupe_key=f"fail-{uuid.uuid4().hex}",
        )
        claimed = await svc.claim(db_session, worker_id="t")
        assert claimed is not None
        item, run = claimed
        assert item.job_name == FAIL_JOB
        await svc.fail(db_session, item, run, error="boom-1", descriptor=descriptor)
        assert item.state == JobState.PENDING
        assert item.attempts == 1
        assert run.status == JobRunStatus.FAILED
        assert item.run_after == clock.now() + timedelta(seconds=1)

        clock.advance(timedelta(seconds=1))
        claimed = await svc.claim(db_session, worker_id="t")
        assert claimed is not None
        item, run = claimed
        await svc.fail(db_session, item, run, error="boom-2", descriptor=descriptor)
        assert item.state == JobState.PENDING
        assert item.attempts == 2
        assert item.run_after == clock.now() + timedelta(seconds=2)

        clock.advance(timedelta(seconds=2))
        claimed = await svc.claim(db_session, worker_id="t")
        assert claimed is not None
        item, run = claimed
        await svc.fail(db_session, item, run, error="boom-3", descriptor=descriptor)
        assert item.state == JobState.FAILED
        assert item.attempts == 3
        assert run.status == JobRunStatus.FAILED
    finally:
        reset_clock()


async def test_cancel_pending_is_not_claimed(db_session: AsyncSession) -> None:
    svc = JobService()
    item = await svc.enqueue(
        db_session,
        PROBE_JOB,
        dedupe_key=f"cancel-pending-{uuid.uuid4().hex}",
        priority=_HIGH_PRIORITY,
    )
    cancelled = await svc.request_cancel(db_session, item.id)
    assert cancelled.state == JobState.CANCELLED
    claimed = await svc.claim(db_session, worker_id="t")
    if claimed is not None:
        other, _run = claimed
        assert other.id != item.id
    fresh = await svc.get_queue_item(db_session, item.id)
    assert fresh.state == JobState.CANCELLED


async def test_worker_cancels_running_at_checkpoint(
    integration_settings: Settings, migrated_database: None
) -> None:
    del migrated_database
    boot = _worker_settings(integration_settings)
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    worker: JobWorker | None = None
    try:
        await _purge_jobs(factory, CANCEL_JOB)
        async with session_scope(factory) as session:
            item = await JobService().enqueue(
                session,
                CANCEL_JOB,
                payload={"token": uuid.uuid4().hex},
                priority=_HIGH_PRIORITY,
                dedupe_key=f"cancel-run-{uuid.uuid4().hex}",
            )
            queue_id = item.id
        worker = JobWorker(boot, factory)
        await worker.start()
        snap = cached_snapshot()
        prime_snapshot_cache(
            replace(
                snap,
                jobs=replace(snap.jobs, worker_poll_seconds=1, shutdown_grace_seconds=3),
            )
        )
        running = await _wait_run(
            factory, queue_id=queue_id, status=JobRunStatus.RUNNING, seconds=10.0
        )
        assert running.queue_id == queue_id
        async with session_scope(factory) as session:
            await JobService().request_cancel(session, queue_id)
        cancelled = await _wait_run(
            factory, queue_id=queue_id, status=JobRunStatus.CANCELLED, seconds=5.0
        )
        assert cancelled.status == JobRunStatus.CANCELLED
        async with session_scope(factory) as session:
            queue_item = await JobService().get_queue_item(session, queue_id)
            assert queue_item.state == JobState.CANCELLED
    finally:
        if worker is not None:
            await worker.stop()
        await _purge_jobs(factory, CANCEL_JOB)
        await engine.dispose()


async def test_reap_stale_resumes_from_checkpoint(db_session: AsyncSession) -> None:
    clock = FrozenClock(datetime(2026, 8, 18, 5, 0, tzinfo=ZoneInfo("UTC")))
    set_clock(clock)
    svc = JobService()
    try:
        await svc.enqueue(
            db_session,
            PROBE_JOB,
            priority=_HIGH_PRIORITY,
            dedupe_key=f"reap-{uuid.uuid4().hex}",
        )
        claimed = await svc.claim(db_session, worker_id="t")
        assert claimed is not None
        item, run = claimed
        assert item.job_name == PROBE_JOB
        await svc.save_checkpoint(db_session, run.id, {"after_id": 7})
        clock.advance(timedelta(minutes=5))
        reaped = await svc.reap_stale(db_session, stale_before=clock.now())
        assert reaped >= 1
        await db_session.refresh(run)
        await db_session.refresh(item)
        assert run.status == JobRunStatus.INTERRUPTED
        assert item.state == JobState.PENDING
        assert item.payload.get("_resume") == {"after_id": 7}
    finally:
        reset_clock()


async def test_cron_tick_enqueues_once(
    integration_settings: Settings,
    migrated_database: None,
    runtime_settings: RuntimeSettings,
) -> None:
    del migrated_database
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    sched = create_scheduler(integration_settings, factory, runtime_settings)
    try:
        job = sched._inner.get_job("cleanup")
        assert job is not None
        await job.func()
        await job.func()
        async with session_scope(factory) as session:
            items = [
                row
                for row in await JobService().list_queue(session, job_name="cleanup")
                if row.dedupe_key == "cron:cleanup"
            ]
            assert len(items) == 1
            assert items[0].enqueued_by == "cron"
            assert items[0].state == JobState.PENDING
    finally:
        await sched.stop()
        async with session_scope(factory) as session:
            queue_ids = list(
                (
                    await session.scalars(
                        select(JobQueueItem.id).where(JobQueueItem.dedupe_key == "cron:cleanup")
                    )
                ).all()
            )
            if queue_ids:
                await session.execute(delete(JobRun).where(JobRun.queue_id.in_(queue_ids)))
            await session.execute(
                delete(JobQueueItem).where(JobQueueItem.dedupe_key == "cron:cleanup")
            )
        await engine.dispose()
