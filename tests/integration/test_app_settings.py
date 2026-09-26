"""运行时配置：同进程快照、on_change、CLI 与审计。"""

from __future__ import annotations

import contextlib
import io
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.cli import main
from meridian.core.config import Settings
from meridian.core.errors import InvalidSettingError, UnknownSettingError
from meridian.dav.auth import get_limiter, reset_limiter
from meridian.db.models.audit import AuditLog
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.app_settings.service import (
    AppSettingsService,
    cached_snapshot,
    invalidate_snapshot_cache,
)
from meridian.domain.resources.service import run_after_commit_hooks
from meridian.jobs.scheduler import create_scheduler, get_active_scheduler
from meridian.main import create_app

pytestmark = pytest.mark.integration

PAST_WINDOW = "occurrence.past_window_days"


@pytest.fixture
def svc() -> AppSettingsService:
    return AppSettingsService()


def _cli(argv: list[str]) -> str:
    stdout = io.StringIO()
    stderr = io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = main(argv)
    assert code == 0, stderr.getvalue()
    return stdout.getvalue()


async def _latest_settings_audit(session: AsyncSession, action: str) -> AuditLog:
    row = await session.scalar(
        select(AuditLog).where(AuditLog.action == action).order_by(AuditLog.id.desc())
    )
    assert row is not None
    return row


async def test_set_visible_in_snapshot_without_restart(
    db_session: AsyncSession, svc: AppSettingsService
) -> None:
    await svc.set(db_session, PAST_WINDOW, 180, actor_id=None, apply=False)
    snap = await svc.get_snapshot(db_session)
    assert snap.occurrence.past_window_days == 180
    entry = await svc.get(db_session, PAST_WINDOW)
    assert entry.value == 180
    assert entry.overridden is True


async def test_unset_restores_default(db_session: AsyncSession, svc: AppSettingsService) -> None:
    await svc.set(db_session, PAST_WINDOW, 180, actor_id=None, apply=False)
    await svc.unset(db_session, PAST_WINDOW, actor_id=None, apply=False)
    snap = await svc.get_snapshot(db_session)
    assert snap.occurrence.past_window_days == 365
    entry = await svc.get(db_session, PAST_WINDOW)
    assert entry.value == 365
    assert entry.default == 365
    assert entry.overridden is False


async def test_set_without_apply_refreshes_cache(
    db_session: AsyncSession, svc: AppSettingsService
) -> None:
    before = await svc.get_snapshot(db_session)
    assert before.occurrence.past_window_days == 365
    await svc.set(db_session, PAST_WINDOW, 180, actor_id=None, apply=False)
    assert cached_snapshot().occurrence.past_window_days == 180
    after = await svc.get_snapshot(db_session)
    assert after.occurrence.past_window_days == 180


async def test_set_without_apply_skips_cleanup(
    db_session: AsyncSession, svc: AppSettingsService
) -> None:
    with patch("meridian.jobs.tasks.cleanup.run_cleanup", new_callable=AsyncMock) as mocked:
        await svc.set(
            db_session,
            "retention.audit_log_days",
            90,
            actor_id=None,
            apply=False,
        )
        mocked.assert_not_called()
    row = await _latest_settings_audit(db_session, "settings.set")
    assert row.detail["key"] == "retention.audit_log_days"
    assert row.detail["apply"] is False


async def test_tombstone_days_rejected_when_below_journal(
    db_session: AsyncSession, svc: AppSettingsService
) -> None:
    with pytest.raises(InvalidSettingError, match="tombstone_days"):
        await svc.set(db_session, "retention.tombstone_days", 30, actor_id=None, apply=False)


async def test_unknown_key_rejected(db_session: AsyncSession, svc: AppSettingsService) -> None:
    with pytest.raises(UnknownSettingError, match="未知配置项"):
        await svc.set(db_session, "no.such_key", 1, actor_id=None, apply=False)


async def test_tier1_key_rejected(db_session: AsyncSession, svc: AppSettingsService) -> None:
    with pytest.raises(UnknownSettingError, match="Tier 1"):
        await svc.set(db_session, "database_url", "postgres://x", actor_id=None, apply=False)


async def test_limiter_picks_up_snapshot_without_apply(
    db_session: AsyncSession, svc: AppSettingsService
) -> None:
    reset_limiter()
    try:
        await svc.set(db_session, "auth.login_max_attempts", 3, actor_id=None, apply=False)
        snap = await svc.get_snapshot(db_session)
        limiter = get_limiter(snap)
        assert limiter._max_failures == 3
    finally:
        reset_limiter()


async def test_apply_reschedules_cleanup_job(
    db_session: AsyncSession,
    svc: AppSettingsService,
    integration_settings: Settings,
    runtime_settings: RuntimeSettings,
) -> None:
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    sched = create_scheduler(integration_settings, factory, runtime_settings)
    try:
        assert get_active_scheduler() is sched
        job = sched._inner.get_job("cleanup")
        assert job is not None
        await svc.set(db_session, "jobs.cleanup_hour", 5, actor_id=None, apply=True)
        await run_after_commit_hooks(db_session)
        job = sched._inner.get_job("cleanup")
        assert job is not None
        trigger_text = str(job.trigger)
        assert "5" in trigger_text
        assert "17" in trigger_text
    finally:
        await sched.stop()
        await engine.dispose()


def test_cli_config_roundtrip(integration_settings: Settings, migrated_database: None) -> None:
    del integration_settings, migrated_database
    try:
        set_out = _cli(["config", "set", PAST_WINDOW, "180"])
        assert "set occurrence.past_window_days=180" in set_out
        get_out = _cli(["config", "get", PAST_WINDOW])
        assert get_out.strip() == "180"
        list_out = _cli(["config", "list"])
        assert "occurrence.past_window_days" in list_out
        assert "on_change=" in list_out
        unset_out = _cli(["config", "unset", PAST_WINDOW])
        assert "unset occurrence.past_window_days" in unset_out
    finally:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            main(["config", "unset", PAST_WINDOW])


async def test_set_writes_audit_log(db_session: AsyncSession, svc: AppSettingsService) -> None:
    before = await svc.get(db_session, PAST_WINDOW)
    await svc.set(db_session, PAST_WINDOW, 180, actor_id=None, apply=False, source="cli")
    row = await _latest_settings_audit(db_session, "settings.set")
    assert row.source == "cli"
    assert row.detail["key"] == PAST_WINDOW
    assert row.detail["old"] == before.value
    assert row.detail["new"] == 180
    assert row.detail["apply"] is False


async def test_apply_reconfigures_logging(
    db_session: AsyncSession, svc: AppSettingsService
) -> None:
    with patch("meridian.core.logging.configure_logging") as mocked:
        await svc.set(db_session, "logging.level", "DEBUG", actor_id=None, apply=True)
        mocked.assert_not_called()
        await run_after_commit_hooks(db_session)
        mocked.assert_called_once_with(
            log_level="DEBUG", log_format="json", error_log_level="ERROR"
        )


async def test_apply_rebuilds_scheduler_tzid(
    db_session: AsyncSession,
    svc: AppSettingsService,
    integration_settings: Settings,
    runtime_settings: RuntimeSettings,
) -> None:
    boot = Settings(
        database_url=integration_settings.database_url,
        app_secret=integration_settings.app_secret,
        scheduler_enabled=True,
        log_format="console",
        log_level="WARNING",
    )
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    sched = create_scheduler(boot, factory, runtime_settings)
    try:
        assert str(sched._inner.timezone) == "UTC"
        await svc.set(db_session, "scheduler.tzid", "Asia/Shanghai", actor_id=None, apply=True)
        await run_after_commit_hooks(db_session)
        active = get_active_scheduler()
        assert active is not None
        assert str(active._inner.timezone) == "Asia/Shanghai"
    finally:
        running = get_active_scheduler()
        if running is not None:
            await running.stop()
        await engine.dispose()


async def test_https_enforcement_picks_up_committed_write(
    integration_settings: Settings, migrated_database: None
) -> None:
    del migrated_database
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    svc = AppSettingsService()
    try:
        with TestClient(create_app(integration_settings)) as client:
            assert client.get("/version").status_code == 200
            async with session_scope(factory) as session:
                await svc.set(session, "security.require_https", True, actor_id=None, apply=False)
            invalidate_snapshot_cache()
            blocked = client.get("/version")
            assert blocked.status_code == 400
            assert blocked.json()["error"]["code"] == "https_required"
    finally:
        async with session_scope(factory) as session:
            await svc.unset(session, "security.require_https", actor_id=None, apply=False)
        await engine.dispose()
