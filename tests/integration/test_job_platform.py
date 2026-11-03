"""任务平台：去重、领取、退避、取消、僵尸回收。"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import replace
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import meridian.jobs.tasks  # noqa: F401
from meridian.core.clock import FrozenClock, reset_clock, set_clock
from meridian.core.config import Settings
from meridian.core.errors import InvalidJobError, UnknownJobError
from meridian.core.job_registry import JOBS, JobDescriptor, register, resolve_concurrency_key
from meridian.db.models.jobs import JobQueueItem, JobRun
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.db.types import JobRunStatus, JobState, JobTrigger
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
RESUME_JOB = "test.platform_resume"
TIMEOUT_JOB = "test.platform_timeout"
LOCK_JOB = "test.platform_lock"
SLEEPER_JOB = "test.platform_sleeper"
INTERVAL_JOB = "test.platform_interval"
PAYLOAD_LOCK_JOB = "test.platform_payload_lock"
_HIGH_PRIORITY = 10_000
_resume_from_log: list[dict[str, object] | None] = []
_PLATFORM_JOBS = (
    PROBE_JOB,
    FAIL_JOB,
    CANCEL_JOB,
    RESUME_JOB,
    TIMEOUT_JOB,
    LOCK_JOB,
    SLEEPER_JOB,
    INTERVAL_JOB,
    PAYLOAD_LOCK_JOB,
)


async def _fail_handler(_ctx: JobContext) -> None:
    raise RuntimeError("platform fail")


async def _cancel_handler(ctx: JobContext) -> None:
    await ctx.checkpoint({"n": 1})
    while not await ctx.should_cancel():  # noqa: ASYNC110
        await asyncio.sleep(0.05)


async def _resume_handler(ctx: JobContext) -> None:
    _resume_from_log.append(None if ctx.resume_from is None else dict(ctx.resume_from))


async def _timeout_handler(_ctx: JobContext) -> None:
    await asyncio.sleep(5)


async def _lock_handler(_ctx: JobContext) -> None:
    await asyncio.sleep(2)


async def _sleeper_handler(ctx: JobContext) -> None:
    for _ in range(600):
        if await ctx.should_cancel():
            return
        await asyncio.sleep(0.05)


async def _payload_lock_handler(_ctx: JobContext) -> None:
    await asyncio.sleep(0.5)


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
    try:
        JOBS.get(RESUME_JOB)
    except UnknownJobError:
        register(
            JobDescriptor(
                name=RESUME_JOB,
                title="platform resume",
                description="hidden resumable probe",
                resumable=True,
                backoff_seconds=(1, 1, 1),
                hidden=True,
            )
        )
    register_handler(RESUME_JOB, _resume_handler)
    try:
        JOBS.get(TIMEOUT_JOB)
    except UnknownJobError:
        register(
            JobDescriptor(
                name=TIMEOUT_JOB,
                title="platform timeout",
                description="hidden timeout probe",
                timeout_seconds=1,
                max_attempts=1,
                hidden=True,
            )
        )
    register_handler(TIMEOUT_JOB, _timeout_handler)
    try:
        JOBS.get(LOCK_JOB)
    except UnknownJobError:
        register(
            JobDescriptor(
                name=LOCK_JOB,
                title="platform lock",
                description="hidden concurrency_key probe",
                concurrency_key="test.platform_lock",
                max_concurrent_runs=2,
                hidden=True,
            )
        )
    register_handler(LOCK_JOB, _lock_handler)
    try:
        JOBS.get(SLEEPER_JOB)
    except UnknownJobError:
        register(
            JobDescriptor(
                name=SLEEPER_JOB,
                title="platform sleeper",
                description="hidden stop-grace probe",
                hidden=True,
            )
        )
    register_handler(SLEEPER_JOB, _sleeper_handler)
    try:
        JOBS.get(INTERVAL_JOB)
    except UnknownJobError:
        register(
            JobDescriptor(
                name=INTERVAL_JOB,
                title="platform interval",
                description="hidden interval scheduler probe",
                default_interval_seconds=86400,
                hidden=True,
            )
        )
    try:
        JOBS.get(PAYLOAD_LOCK_JOB)
    except UnknownJobError:
        register(
            JobDescriptor(
                name=PAYLOAD_LOCK_JOB,
                title="platform payload lock",
                description="hidden payload concurrency_key probe",
                concurrency_key="test.payload_lock",
                concurrency_key_payload_fields=("source_id",),
                max_concurrent_runs=2,
                hidden=True,
            )
        )
    register_handler(PAYLOAD_LOCK_JOB, _payload_lock_handler)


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


async def _wait_queue(
    factory: async_sessionmaker[AsyncSession],
    *,
    queue_id: int,
    state: str,
    seconds: float,
) -> JobQueueItem:
    seen: list[str] = []
    try:
        async with asyncio.timeout(seconds):
            for _ in range(10_000):
                async with session_scope(factory) as session:
                    item = await JobService().get_queue_item(session, queue_id)
                    seen.append(item.state)
                    if item.state == state:
                        return item
                await asyncio.sleep(0.05)
    except TimeoutError:
        pass
    raise AssertionError(
        f"queue {queue_id} never reached state {state!r} within {seconds}s; saw {seen}"
    )


async def _wait_job_run(
    factory: async_sessionmaker[AsyncSession],
    *,
    job_name: str,
    status: str,
    seconds: float,
) -> JobRun:
    seen: list[str] = []
    try:
        async with asyncio.timeout(seconds):
            for _ in range(10_000):
                async with session_scope(factory) as session:
                    runs = await JobService().list_runs(session, job_name=job_name, limit=20)
                    seen = [run.status for run in runs]
                    for run in runs:
                        if run.status == status:
                            return run
                await asyncio.sleep(0.05)
    except TimeoutError:
        pass
    raise AssertionError(
        f"job {job_name} had no run with status {status!r} within {seconds}s; saw {seen}"
    )


def _prime_jobs(
    *,
    worker_poll_seconds: int | None = None,
    worker_concurrency: int | None = None,
    shutdown_grace_seconds: int | None = None,
    lock_retry_seconds: int | None = None,
    reaper_interval_seconds: int | None = None,
) -> None:
    snap = cached_snapshot()
    jobs = snap.jobs
    prime_snapshot_cache(
        replace(
            snap,
            jobs=replace(
                jobs,
                worker_poll_seconds=(
                    jobs.worker_poll_seconds if worker_poll_seconds is None else worker_poll_seconds
                ),
                worker_concurrency=(
                    jobs.worker_concurrency if worker_concurrency is None else worker_concurrency
                ),
                shutdown_grace_seconds=(
                    jobs.shutdown_grace_seconds
                    if shutdown_grace_seconds is None
                    else shutdown_grace_seconds
                ),
                lock_retry_seconds=(
                    jobs.lock_retry_seconds if lock_retry_seconds is None else lock_retry_seconds
                ),
                reaper_interval_seconds=(
                    jobs.reaper_interval_seconds
                    if reaper_interval_seconds is None
                    else reaper_interval_seconds
                ),
            ),
        )
    )


async def _prime_and_start(
    integration_settings: Settings,
    factory: async_sessionmaker[AsyncSession],
    *,
    worker_poll_seconds: int = 1,
    worker_concurrency: int | None = None,
    shutdown_grace_seconds: int = 3,
    lock_retry_seconds: int | None = None,
) -> JobWorker:
    boot = _worker_settings(integration_settings)
    _prime_jobs(
        worker_poll_seconds=worker_poll_seconds,
        worker_concurrency=worker_concurrency,
        shutdown_grace_seconds=shutdown_grace_seconds,
        lock_retry_seconds=lock_retry_seconds,
    )
    worker = JobWorker(boot, factory)
    await worker.start()
    _prime_jobs(
        worker_poll_seconds=worker_poll_seconds,
        worker_concurrency=worker_concurrency,
        shutdown_grace_seconds=shutdown_grace_seconds,
        lock_retry_seconds=lock_retry_seconds,
    )
    return worker


async def _purge_queue_ids(factory: async_sessionmaker[AsyncSession], *queue_ids: int) -> None:
    ids = list(queue_ids)
    if not ids:
        return
    async with session_scope(factory) as session:
        await session.execute(delete(JobRun).where(JobRun.queue_id.in_(ids)))
        await session.execute(delete(JobQueueItem).where(JobQueueItem.id.in_(ids)))


async def _claim_among(
    session: AsyncSession,
    *,
    worker_id: str,
    queue_ids: set[int],
) -> tuple[JobQueueItem, JobRun]:
    extras: list[str] = []
    for _ in range(100):
        claimed = await JobService().claim(session, worker_id=worker_id)
        if claimed is None:
            break
        item, run = claimed
        if item.id in queue_ids:
            return item, run
        extras.append(f"{item.job_name}:{item.id}")
    raise AssertionError(f"did not claim among {sorted(queue_ids)}; extras={extras}")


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


async def test_reap_stale_non_resumable_has_no_resume(db_session: AsyncSession) -> None:
    clock = FrozenClock(datetime(2026, 8, 18, 5, 0, tzinfo=ZoneInfo("UTC")))
    set_clock(clock)
    svc = JobService()
    try:
        await svc.enqueue(
            db_session,
            PROBE_JOB,
            priority=_HIGH_PRIORITY,
            dedupe_key=f"reap-probe-{uuid.uuid4().hex}",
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
        assert "_resume" not in item.payload
    finally:
        reset_clock()


async def test_reap_stale_resumes_from_checkpoint(db_session: AsyncSession) -> None:
    clock = FrozenClock(datetime(2026, 8, 18, 5, 0, tzinfo=ZoneInfo("UTC")))
    set_clock(clock)
    svc = JobService()
    try:
        await svc.enqueue(
            db_session,
            RESUME_JOB,
            priority=_HIGH_PRIORITY,
            dedupe_key=f"reap-resume-{uuid.uuid4().hex}",
        )
        claimed = await svc.claim(db_session, worker_id="t")
        assert claimed is not None
        item, run = claimed
        assert item.job_name == RESUME_JOB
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


async def test_claim_order_priority_then_run_after(db_session: AsyncSession) -> None:
    clock = FrozenClock(datetime(2026, 8, 18, 6, 0, tzinfo=ZoneInfo("UTC")))
    set_clock(clock)
    svc = JobService()
    try:
        now = clock.now()
        # Unique band above leftover rows (often 0 or _HIGH_PRIORITY). Relative order is 10 / 10 / 0.
        high = 99_010
        low = 99_000
        newer = await svc.enqueue(
            db_session,
            PROBE_JOB,
            priority=high,
            run_after=now - timedelta(seconds=1),
            dedupe_key=f"claim-newer-{uuid.uuid4().hex}",
        )
        low_item = await svc.enqueue(
            db_session,
            PROBE_JOB,
            priority=low,
            run_after=now - timedelta(seconds=10),
            dedupe_key=f"claim-low-{uuid.uuid4().hex}",
        )
        older = await svc.enqueue(
            db_session,
            PROBE_JOB,
            priority=high,
            run_after=now - timedelta(seconds=20),
            dedupe_key=f"claim-older-{uuid.uuid4().hex}",
        )
        wanted = {newer.id, low_item.id, older.id}
        first, _run = await _claim_among(db_session, worker_id="t", queue_ids=wanted)
        second, _run = await _claim_among(db_session, worker_id="t", queue_ids=wanted - {first.id})
        third, _run = await _claim_among(
            db_session, worker_id="t", queue_ids=wanted - {first.id, second.id}
        )
        assert [item.job_name for item in (first, second, third)] == [PROBE_JOB] * 3
        assert [first.id, second.id, third.id] == [older.id, newer.id, low_item.id]
        assert (first.priority, second.priority, third.priority) == (high, high, low)
    finally:
        reset_clock()


async def test_enqueue_rejects_reserved_and_non_json_payload(
    db_session: AsyncSession,
) -> None:
    svc = JobService()
    payloads: tuple[dict[str, object], ...] = (
        {"_trigger": "manual"},
        {"_actor_id": 1},
        {"_resume": {"after_id": 1}},
        {"when": datetime(2026, 8, 18, tzinfo=ZoneInfo("UTC"))},
        {"raw": b"x"},
        {"n": float("inf")},
    )
    for payload in payloads:
        with pytest.raises(InvalidJobError):
            await svc.enqueue(db_session, PROBE_JOB, payload=payload)
    item = await svc.enqueue(
        db_session,
        PROBE_JOB,
        payload={"ok": True},
        priority=_HIGH_PRIORITY,
        dedupe_key=f"payload-ok-{uuid.uuid4().hex}",
    )
    assert item.payload["ok"] is True
    assert item.payload["_trigger"] == JobTrigger.MANUAL
    assert "_resume" not in item.payload
    assert "_actor_id" not in item.payload


async def test_worker_runs_occurrence_window_to_success(
    integration_settings: Settings, migrated_database: None
) -> None:
    del migrated_database
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    worker: JobWorker | None = None
    queue_id: int | None = None
    try:
        await _purge_jobs(factory, *_PLATFORM_JOBS)
        async with session_scope(factory) as session:
            item = await JobService().enqueue(
                session,
                "occurrence_window",
                trigger=JobTrigger.MANUAL,
                priority=_HIGH_PRIORITY,
                dedupe_key=f"ow-{uuid.uuid4().hex}",
            )
            queue_id = item.id
        worker = await _prime_and_start(integration_settings, factory)
        await _wait_run(factory, queue_id=queue_id, status=JobRunStatus.SUCCEEDED, seconds=30.0)
        done = await _wait_queue(factory, queue_id=queue_id, state=JobState.DONE, seconds=5.0)
        assert done.state == JobState.DONE
    finally:
        if worker is not None:
            await worker.stop()
        if queue_id is not None:
            await _purge_queue_ids(factory, queue_id)
        await _purge_jobs(factory, *_PLATFORM_JOBS)
        await engine.dispose()


async def test_worker_start_reaps_other_worker_and_resumes(
    integration_settings: Settings, migrated_database: None
) -> None:
    del migrated_database
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    worker: JobWorker | None = None
    _resume_from_log.clear()
    try:
        await _purge_jobs(factory, *_PLATFORM_JOBS)
        async with session_scope(factory) as session:
            item = await JobService().enqueue(
                session,
                RESUME_JOB,
                priority=_HIGH_PRIORITY,
                dedupe_key=f"resume-live-{uuid.uuid4().hex}",
            )
            queue_id = item.id
            claimed = await JobService().claim(session, worker_id="dead-worker")
            assert claimed is not None
            claimed_item, run = claimed
            assert claimed_item.id == queue_id
            assert claimed_item.job_name == RESUME_JOB
            await JobService().save_checkpoint(session, run.id, {"after_id": 7})
        worker = await _prime_and_start(integration_settings, factory)
        succeeded = await _wait_run(
            factory, queue_id=queue_id, status=JobRunStatus.SUCCEEDED, seconds=15.0
        )
        assert succeeded.worker_id != "dead-worker"
        assert {"after_id": 7} in _resume_from_log
    finally:
        if worker is not None:
            await worker.stop()
        await _purge_jobs(factory, *_PLATFORM_JOBS)
        await engine.dispose()


async def test_worker_fail_backoff_marks_failed(
    integration_settings: Settings, migrated_database: None
) -> None:
    del migrated_database
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    worker: JobWorker | None = None
    try:
        await _purge_jobs(factory, *_PLATFORM_JOBS)
        async with session_scope(factory) as session:
            item = await JobService().enqueue(
                session,
                FAIL_JOB,
                priority=_HIGH_PRIORITY,
                dedupe_key=f"fail-live-{uuid.uuid4().hex}",
            )
            queue_id = item.id
        worker = await _prime_and_start(integration_settings, factory)
        failed = await _wait_queue(factory, queue_id=queue_id, state=JobState.FAILED, seconds=15.0)
        assert failed.attempts == 3
        async with session_scope(factory) as session:
            runs = await JobService().list_runs(session, queue_id=queue_id, limit=10)
            failed_runs = [run for run in runs if run.status == JobRunStatus.FAILED]
            assert len(failed_runs) == 3 or failed.attempts == 3
    finally:
        if worker is not None:
            await worker.stop()
        await _purge_jobs(factory, *_PLATFORM_JOBS)
        await engine.dispose()


async def test_worker_timeout_fails_run(
    integration_settings: Settings, migrated_database: None
) -> None:
    del migrated_database
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    worker: JobWorker | None = None
    try:
        await _purge_jobs(factory, *_PLATFORM_JOBS)
        async with session_scope(factory) as session:
            item = await JobService().enqueue(
                session,
                TIMEOUT_JOB,
                priority=_HIGH_PRIORITY,
                dedupe_key=f"timeout-{uuid.uuid4().hex}",
            )
            queue_id = item.id
        worker = await _prime_and_start(integration_settings, factory, shutdown_grace_seconds=1)
        run = await _wait_run(factory, queue_id=queue_id, status=JobRunStatus.FAILED, seconds=8.0)
        async with session_scope(factory) as session:
            item = await JobService().get_queue_item(session, queue_id)
            error = run.error or item.last_error or ""
        assert "timed out" in error
    finally:
        if worker is not None:
            await worker.stop()
        await _purge_jobs(factory, *_PLATFORM_JOBS)
        await engine.dispose()


async def test_worker_concurrency_key_skips_busy(
    integration_settings: Settings, migrated_database: None
) -> None:
    del migrated_database
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    worker: JobWorker | None = None
    try:
        await _purge_jobs(factory, *_PLATFORM_JOBS)
        async with session_scope(factory) as session:
            first = await JobService().enqueue(
                session,
                LOCK_JOB,
                priority=_HIGH_PRIORITY,
                dedupe_key=f"lock-a-{uuid.uuid4().hex}",
            )
            second = await JobService().enqueue(
                session,
                LOCK_JOB,
                priority=_HIGH_PRIORITY,
                dedupe_key=f"lock-b-{uuid.uuid4().hex}",
            )
            queue_ids = {first.id, second.id}
        worker = await _prime_and_start(
            integration_settings,
            factory,
            worker_concurrency=2,
            lock_retry_seconds=5,
            worker_poll_seconds=1,
        )
        skipped = await _wait_job_run(
            factory, job_name=LOCK_JOB, status=JobRunStatus.SKIPPED, seconds=8.0
        )
        assert skipped.queue_id in queue_ids
        winner_id = next(qid for qid in queue_ids if qid != skipped.queue_id)
        await _wait_run(factory, queue_id=winner_id, status=JobRunStatus.SUCCEEDED, seconds=8.0)
        async with session_scope(factory) as session:
            skipped_item = await JobService().get_queue_item(session, skipped.queue_id)
            assert skipped_item.attempts == 0 or skipped_item.state in {
                JobState.PENDING,
                JobState.DONE,
            }
            if skipped_item.state == JobState.PENDING:
                assert skipped_item.attempts == 0
    finally:
        if worker is not None:
            await worker.stop()
        await _purge_jobs(factory, *_PLATFORM_JOBS)
        await engine.dispose()


async def test_worker_stop_after_grace_cancels_leftover(
    integration_settings: Settings, migrated_database: None
) -> None:
    del migrated_database
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    worker: JobWorker | None = None
    try:
        await _purge_jobs(factory, *_PLATFORM_JOBS)
        async with session_scope(factory) as session:
            item = await JobService().enqueue(
                session,
                SLEEPER_JOB,
                priority=_HIGH_PRIORITY,
                dedupe_key=f"sleeper-{uuid.uuid4().hex}",
            )
            queue_id = item.id
        worker = await _prime_and_start(integration_settings, factory, shutdown_grace_seconds=1)
        await _wait_run(factory, queue_id=queue_id, status=JobRunStatus.RUNNING, seconds=10.0)
        async with asyncio.timeout(5):
            await worker.stop()
        worker = None
        async with session_scope(factory) as session:
            runs = await JobService().list_runs(session, queue_id=queue_id, limit=10)
            assert any(
                run.status in {JobRunStatus.INTERRUPTED, JobRunStatus.CANCELLED} for run in runs
            )
    finally:
        if worker is not None:
            async with asyncio.timeout(5):
                await worker.stop()
        await _purge_jobs(factory, *_PLATFORM_JOBS)
        await engine.dispose()


async def test_create_scheduler_adds_interval_job(
    integration_settings: Settings,
    migrated_database: None,
    runtime_settings: RuntimeSettings,
) -> None:
    del migrated_database
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    sched = create_scheduler(integration_settings, factory, runtime_settings)
    try:
        job = sched._inner.get_job(INTERVAL_JOB)
        assert job is not None
        assert isinstance(job.trigger, IntervalTrigger)
        assert job.trigger.interval.total_seconds() == 86400
    finally:
        await sched.stop()
        await engine.dispose()


async def test_worker_payload_concurrency_keys_run_in_parallel(
    integration_settings: Settings, migrated_database: None
) -> None:
    del migrated_database
    descriptor = JOBS.get(PAYLOAD_LOCK_JOB)
    assert resolve_concurrency_key(descriptor, {"source_id": 1}) == "test.payload_lock:1"
    assert resolve_concurrency_key(descriptor, {"source_id": 2}) == "test.payload_lock:2"
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    worker: JobWorker | None = None
    try:
        await _purge_jobs(factory, *_PLATFORM_JOBS)
        async with session_scope(factory) as session:
            first = await JobService().enqueue(
                session,
                PAYLOAD_LOCK_JOB,
                payload={"source_id": 1},
                priority=_HIGH_PRIORITY,
                dedupe_key=f"payload-lock-a-{uuid.uuid4().hex}",
            )
            second = await JobService().enqueue(
                session,
                PAYLOAD_LOCK_JOB,
                payload={"source_id": 2},
                priority=_HIGH_PRIORITY,
                dedupe_key=f"payload-lock-b-{uuid.uuid4().hex}",
            )
            queue_ids = (first.id, second.id)
        worker = await _prime_and_start(
            integration_settings,
            factory,
            worker_concurrency=2,
            lock_retry_seconds=30,
            worker_poll_seconds=1,
        )
        for queue_id in queue_ids:
            await _wait_run(factory, queue_id=queue_id, status=JobRunStatus.SUCCEEDED, seconds=10.0)
        async with session_scope(factory) as session:
            for queue_id in queue_ids:
                runs = await JobService().list_runs(session, queue_id=queue_id, limit=10)
                assert runs
                assert all(run.status != JobRunStatus.SKIPPED for run in runs)
    finally:
        if worker is not None:
            await worker.stop()
        await _purge_jobs(factory, *_PLATFORM_JOBS)
        await engine.dispose()
