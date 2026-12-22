"""恢复启动保留第三方插件的队列任务和待投递提醒。"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from meridian.db.models.jobs import JobQueueItem, JobRun
from meridian.db.models.reminder_notification import ReminderNotification, ReminderProviderDelivery
from meridian.db.models.user import User
from meridian.db.types import JobRunStatus, JobState, JobTrigger
from meridian.domain.jobs.service import JobService
from meridian.domain.reminders.outbox import _claim_deliveries
from meridian.plugins.loader import load_plugins, reset_loaded_plugins

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _reset_plugins() -> Iterator[None]:
    reset_loaded_plugins()
    yield
    reset_loaded_plugins()


async def test_unavailable_jobs_keep_queue_state_and_attempts(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    load_plugins(in_tree_root=tmp_path, safe_mode=True)
    now = datetime.now(UTC) - timedelta(minutes=1)
    plugin_job = "plugin.temporarily_missing.pull"
    queued = JobQueueItem(job_name=plugin_job, priority=20_000, run_after=now)
    waiting = JobQueueItem(job_name=plugin_job, state=JobState.WAITING, run_after=now)
    orphan = JobQueueItem(job_name=plugin_job, state=JobState.RUNNING, attempts=1, run_after=now)
    builtin = JobQueueItem(job_name="reminders", priority=10_000, run_after=now)
    db_session.add_all([queued, waiting, orphan, builtin])
    await db_session.flush()
    interrupted = JobRun(
        job_name=plugin_job,
        queue_id=orphan.id,
        status=JobRunStatus.RUNNING,
        trigger=JobTrigger.MANUAL,
        started_at=now,
        heartbeat_at=now,
    )
    db_session.add(interrupted)
    await db_session.flush()

    service = JobService()
    claimed = await service.claim(db_session, worker_id="recovery")
    assert claimed is not None and claimed[0].id == builtin.id
    assert (queued.state, queued.attempts) == (JobState.PENDING, 0)
    assert waiting.id not in {item.id for item in await service.list_waiting(db_session)}
    await service.reap_stale(
        db_session, stale_before=datetime.now(UTC), exclude_worker_id="recovery"
    )
    assert interrupted.status == JobRunStatus.RUNNING
    assert (orphan.state, orphan.attempts) == (JobState.RUNNING, 1)

    load_plugins(in_tree_root=tmp_path)
    claimed = await service.claim(db_session, worker_id="strict")
    assert claimed is not None and claimed[0].id == queued.id
    assert queued.attempts == 1
    assert waiting.id in {item.id for item in await service.list_waiting(db_session)}


async def test_missing_plugin_providers_and_types_do_not_block_other_deliveries(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    (tmp_path / "available").mkdir()
    (tmp_path / "available" / "__init__.py").write_text("def register(ctx): pass")
    load_plugins(in_tree_root=tmp_path, safe_mode=True)
    user = User(username=f"recovery-{uuid4().hex}", display_name="Recovery", password_hash="test")
    db_session.add(user)
    await db_session.flush()
    rows: list[ReminderProviderDelivery] = []
    for index, (kind, provider) in enumerate(
        (
            ("work_soon", "plugin_temporarily_missing_mail"),
            ("plugin_temporarily_missing_report", "browser"),
            ("plugin_direct:missing", "browser"),
            ("plugin_direct:available", "browser"),
            ("plugin_direct", "browser"),
        )
    ):
        notification = ReminderNotification(
            user_id=user.id, event_key=str(index), type=kind, title="Test", body="Test"
        )
        db_session.add(notification)
        await db_session.flush()
        row = ReminderProviderDelivery(notification_id=notification.id, provider_id=provider)
        db_session.add(row)
        rows.append(row)
    await db_session.flush()
    factory = async_sessionmaker(
        bind=await db_session.connection(), join_transaction_mode="create_savepoint"
    )
    now = datetime.now(UTC) + timedelta(seconds=1)

    claims = await _claim_deliveries(factory, frozenset({"browser"}), now, limit=2)

    assert claims == [(rows[3].id, "browser"), (rows[4].id, "browser")]
    for row in rows[:3]:
        await db_session.refresh(row)
        assert (row.status, row.attempts, row.locked_at) == ("pending", 0, None)

    load_plugins(in_tree_root=tmp_path)
    providers = frozenset({"browser", "plugin_temporarily_missing_mail"})
    claims = await _claim_deliveries(factory, providers, now, limit=2)
    assert claims == [(rows[0].id, rows[0].provider_id), (rows[1].id, "browser")]
