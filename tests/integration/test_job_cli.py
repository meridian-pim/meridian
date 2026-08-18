"""任务 CLI：入队、列表、取消、重试、status、restart。"""

from __future__ import annotations

import asyncio
import contextlib
import io
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

import meridian.jobs.tasks  # noqa: F401
from meridian.cli import main
from meridian.core.clock import get_clock
from meridian.core.config import Settings, get_settings
from meridian.core.errors import JobConflictError, UnknownJobError
from meridian.core.job_registry import JOBS, JobDescriptor, register
from meridian.db.models.jobs import JobQueueItem, JobRun
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.db.types import JobState
from meridian.domain.jobs.service import JobService

pytestmark = pytest.mark.integration

HIDDEN_JOB = "test.cli_hidden"
_HIGH_PRIORITY = 50_000
_PURGE_NAMES = (
    "cleanup",
    "occurrence_window",
    "system.restart",
    "system.reindex",
    HIDDEN_JOB,
)


def _ensure_hidden_job() -> None:
    try:
        JOBS.get(HIDDEN_JOB)
    except UnknownJobError:
        register(
            JobDescriptor(
                name=HIDDEN_JOB,
                title="cli hidden",
                description="hidden job for CLI list --all",
                hidden=True,
            )
        )


_ensure_hidden_job()


def _cli(argv: list[str]) -> str:
    stdout = io.StringIO()
    stderr = io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = main(argv)
    assert code == 0, stderr.getvalue()
    return stdout.getvalue()


def _cli_fail(argv: list[str]) -> tuple[int, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        try:
            code = main(argv)
        except SystemExit as exc:
            raw = exc.code
            code = raw if isinstance(raw, int) else 1
    return code, stderr.getvalue()


def _field(output: str, name: str) -> str:
    prefix = f"{name}="
    for token in output.split():
        if token.startswith(prefix):
            return token.removeprefix(prefix)
    raise AssertionError(f"{name} not in {output!r}")


def _queue_id(output: str) -> int:
    return int(_field(output, "queue_id"))


def _queue_line(output: str, queue_id: int) -> str:
    needle = f"queue_id={queue_id}  "
    for line in output.splitlines():
        if line.startswith(needle):
            return line
    raise AssertionError(f"queue_id={queue_id} not in {output!r}")


@asynccontextmanager
async def _session(settings: Settings) -> AsyncIterator[AsyncSession]:
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    try:
        async with session_scope(factory) as session:
            yield session
    finally:
        await engine.dispose()


async def _purge_jobs(settings: Settings, *names: str) -> None:
    async with _session(settings) as session:
        await session.execute(delete(JobRun).where(JobRun.job_name.in_(names)))
        await session.execute(delete(JobQueueItem).where(JobQueueItem.job_name.in_(names)))


async def _has_run(settings: Settings, run_id: int) -> bool:
    async with _session(settings) as session:
        return await session.get(JobRun, run_id) is not None


async def _get_queue(settings: Settings, queue_id: int) -> JobQueueItem:
    async with _session(settings) as session:
        return await JobService().get_queue_item(session, queue_id)


async def _prepare_claim(session: AsyncSession, queue_id: int) -> tuple[JobQueueItem, JobRun]:
    svc = JobService()
    item = await svc.get_queue_item(session, queue_id)
    item.priority = _HIGH_PRIORITY
    await session.flush()
    claimed = await svc.claim(session, worker_id="cli-test")
    assert claimed is not None
    claimed_item, run = claimed
    assert claimed_item.id == queue_id
    return claimed_item, run


async def _claim_complete(settings: Settings, queue_id: int) -> int:
    async with _session(settings) as session:
        item, run = await _prepare_claim(session, queue_id)
        await JobService().complete(session, item, run, stats={"ok": True})
        return int(run.id)


async def _claim_fail(settings: Settings, queue_id: int) -> None:
    async with _session(settings) as session:
        item, run = await _prepare_claim(session, queue_id)
        item.max_attempts = 1
        await JobService().fail(
            session,
            item,
            run,
            error="cli-test-fail",
            descriptor=JOBS.get(item.job_name),
        )
        assert item.state == JobState.FAILED


async def _claim_leave_running(settings: Settings, queue_id: int) -> int:
    async with _session(settings) as session:
        _item, run = await _prepare_claim(session, queue_id)
        return int(run.id)


def test_jobs_run_list_show_and_runs(
    integration_settings: Settings, migrated_database: None
) -> None:
    del migrated_database
    try:
        asyncio.run(_purge_jobs(integration_settings, *_PURGE_NAMES))
        enqueued = _cli(["jobs", "run", "cleanup"])
        queue_id = _queue_id(enqueued)
        assert _field(enqueued, "job") == "cleanup"
        assert _field(enqueued, "state") == "pending"

        listed = _cli(["jobs", "list"])
        line = _queue_line(listed, queue_id)
        assert "job=cleanup" in line
        assert "state=pending" in line
        assert "attempts=" in line
        assert "dedupe_key=manual:cleanup" in line

        if not asyncio.run(_has_run(integration_settings, queue_id)):
            shown_queue = _cli(["jobs", "show", str(queue_id)])
            assert "kind=queue" in shown_queue
            assert f"queue_id={queue_id}" in shown_queue
            assert "job=cleanup" in shown_queue

        run_id = asyncio.run(_claim_complete(integration_settings, queue_id))
        shown_run = _cli(["jobs", "show", str(run_id)])
        assert "kind=run" in shown_run
        assert f"run_id={run_id}" in shown_run
        assert "job=cleanup" in shown_run

        runs = _cli(["jobs", "runs", "--job", "cleanup"])
        assert f"run_id={run_id}" in runs
        assert "job=cleanup" in runs
    finally:
        asyncio.run(_purge_jobs(integration_settings, *_PURGE_NAMES))


def test_jobs_cancel_pending(integration_settings: Settings, migrated_database: None) -> None:
    del migrated_database
    key = f"cli-cancel-{uuid.uuid4().hex}"
    try:
        asyncio.run(_purge_jobs(integration_settings, "cleanup"))
        queue_id = _queue_id(_cli(["jobs", "run", "cleanup", "--dedupe-key", key]))
        cancelled = _cli(["jobs", "cancel", str(queue_id)])
        assert _field(cancelled, "state") == "cancelled"
        line = _queue_line(_cli(["jobs", "list", "--job", "cleanup"]), queue_id)
        assert "state=cancelled" in line
    finally:
        asyncio.run(_purge_jobs(integration_settings, "cleanup"))


def test_jobs_retry_terminal_states(
    integration_settings: Settings, migrated_database: None
) -> None:
    del migrated_database
    try:
        asyncio.run(_purge_jobs(integration_settings, "cleanup"))
        cancelled_id = _queue_id(
            _cli(["jobs", "run", "cleanup", "--dedupe-key", f"cli-retry-c-{uuid.uuid4().hex}"])
        )
        failed_id = _queue_id(
            _cli(["jobs", "run", "cleanup", "--dedupe-key", f"cli-retry-f-{uuid.uuid4().hex}"])
        )
        done_id = _queue_id(
            _cli(["jobs", "run", "cleanup", "--dedupe-key", f"cli-retry-d-{uuid.uuid4().hex}"])
        )

        assert _field(_cli(["jobs", "cancel", str(cancelled_id)]), "state") == "cancelled"
        asyncio.run(_claim_fail(integration_settings, failed_id))
        asyncio.run(_claim_complete(integration_settings, done_id))
        assert asyncio.run(_get_queue(integration_settings, failed_id)).state == JobState.FAILED
        assert asyncio.run(_get_queue(integration_settings, done_id)).state == JobState.DONE

        for queue_id in (cancelled_id, failed_id, done_id):
            retried = _cli(["jobs", "retry", str(queue_id)])
            assert _field(retried, "state") == "pending"
            assert asyncio.run(_get_queue(integration_settings, queue_id)).state == JobState.PENDING
    finally:
        asyncio.run(_purge_jobs(integration_settings, "cleanup"))


async def test_job_service_retry_conflict_on_active_dedupe(db_session: AsyncSession) -> None:
    key = f"cli-conflict-{uuid.uuid4().hex}"
    now = get_clock().now()
    done = JobQueueItem(
        job_name="cleanup",
        payload={"_trigger": "manual"},
        dedupe_key=key,
        state=JobState.DONE,
        attempts=1,
        max_attempts=3,
        run_after=now,
    )
    pending = JobQueueItem(
        job_name="cleanup",
        payload={"_trigger": "manual"},
        dedupe_key=key,
        state=JobState.PENDING,
        attempts=0,
        max_attempts=3,
        run_after=now,
    )
    db_session.add_all((done, pending))
    await db_session.flush()

    with pytest.raises(JobConflictError, match="dedupe_key"):
        await JobService().retry(db_session, done.id)


def test_jobs_list_hides_hidden_jobs(
    integration_settings: Settings, migrated_database: None
) -> None:
    del migrated_database
    try:
        asyncio.run(_purge_jobs(integration_settings, HIDDEN_JOB))
        enqueued = _cli(["jobs", "run", HIDDEN_JOB])
        assert _field(enqueued, "job") == HIDDEN_JOB
        listed = _cli(["jobs", "list"])
        assert HIDDEN_JOB not in listed
        listed_all = _cli(["jobs", "list", "--all"])
        assert f"job={HIDDEN_JOB}" in listed_all
        assert f"queue_id={_queue_id(enqueued)}" in listed_all
    finally:
        asyncio.run(_purge_jobs(integration_settings, HIDDEN_JOB))


def test_status_prints_queue_depth(
    integration_settings: Settings,
    migrated_database: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del migrated_database
    for key in (
        "ALL_PROXY",
        "all_proxy",
        "HTTPS_PROXY",
        "https_proxy",
        "HTTP_PROXY",
        "http_proxy",
        "SOCKS_PROXY",
        "socks_proxy",
    ):
        monkeypatch.delenv(key, raising=False)
    try:
        asyncio.run(_purge_jobs(integration_settings, HIDDEN_JOB))
        queue_id = _queue_id(
            _cli(["jobs", "run", HIDDEN_JOB, "--dedupe-key", f"cli-status-{uuid.uuid4().hex}"])
        )
        run_id = asyncio.run(_claim_leave_running(integration_settings, queue_id))
        out = _cli(["status"])
        assert "queue_pending=" in out
        assert "queue_running=" in out
        assert f"running job={HIDDEN_JOB} run_id={run_id}" in out
    finally:
        asyncio.run(_purge_jobs(integration_settings, HIDDEN_JOB))


def test_restart_enqueues_system_restart(
    integration_settings: Settings,
    migrated_database: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del migrated_database
    monkeypatch.setenv("RESTART_STRATEGY", "disabled")
    get_settings.cache_clear()
    try:
        asyncio.run(_purge_jobs(integration_settings, "system.restart"))
        out = _cli(["restart"])
        assert "restart queued queue_id=" in out
        queue_id = _queue_id(out)
        item = asyncio.run(_get_queue(integration_settings, queue_id))
        assert item.job_name == "system.restart"
        assert item.state == JobState.PENDING
        assert item.dedupe_key == "system.restart"
    finally:
        asyncio.run(_purge_jobs(integration_settings, "system.restart"))
        get_settings.cache_clear()


def test_jobs_run_reindex_payload(integration_settings: Settings, migrated_database: None) -> None:
    del migrated_database
    try:
        asyncio.run(_purge_jobs(integration_settings, "system.reindex"))
        enqueued = _cli(["jobs", "run", "system.reindex", "--payload", '{"slug":"calendar"}'])
        queue_id = _queue_id(enqueued)
        assert _field(enqueued, "job") == "system.reindex"
        assert _field(enqueued, "state") == "pending"
        item = asyncio.run(_get_queue(integration_settings, queue_id))
        assert item.payload.get("slug") == "calendar"

        code, err = _cli_fail(["jobs", "run", "system.reindex", "--payload", "[]"])
        assert code != 0
        assert "payload 必须是 JSON 对象" in err
    finally:
        asyncio.run(_purge_jobs(integration_settings, "system.reindex"))
