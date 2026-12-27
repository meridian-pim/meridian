"""外部同步运行历史：落库计数、管理端分页、保留裁剪。"""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import FrozenClock, get_clock
from meridian.core.config import Settings
from meridian.db.models.external import ExternalSyncRun
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.db.types import SyncRunOutcome
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.external_sources.runs import ExternalSyncRunService
from meridian.domain.external_sources.service import ExternalSourceService
from meridian.domain.maintenance.service import CleanupService
from meridian.domain.users.service import UserService
from tests.conftest import TEST_USER_TZID
from tests.integration.conftest import login

pytestmark = pytest.mark.integration


@pytest.fixture
async def admin_account(integration_settings: Settings, migrated_database: None) -> tuple[str, str]:
    del migrated_database
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    username = f"admin-{uuid.uuid4().hex[:12]}"
    password = "login-pw"
    try:
        async with session_scope(factory) as session:
            await UserService().create_user(
                session,
                username=username,
                password=password,
                tzid=TEST_USER_TZID,
                runtime=RuntimeSettings.defaults(),
                is_admin=True,
            )
        return username, password
    finally:
        await engine.dispose()


async def _seed_source(session: AsyncSession, runtime: RuntimeSettings, app_secret: str) -> int:
    user = await UserService().create_user(
        session,
        username=f"sync-hist-{uuid.uuid4().hex[:12]}",
        password="pw",
        tzid=TEST_USER_TZID,
        runtime=runtime,
    )
    source = await ExternalSourceService().create(
        session,
        user_id=user.id,
        name="History",
        base_url="https://cal.example.test/dav/",
        username=None,
        password=None,
        runtime=runtime,
        app_secret=app_secret,
    )
    return source.id


async def test_sync_run_record_and_list_page(
    db_session: AsyncSession, integration_settings: Settings
) -> None:
    runtime = RuntimeSettings.defaults()
    source_id = await _seed_source(db_session, runtime, integration_settings.app_secret)
    service = ExternalSyncRunService()
    now = get_clock().now()
    await service.record(
        db_session,
        source_id=source_id,
        started_at=now,
        finished_at=now,
        outcome=SyncRunOutcome.SUCCESS,
        created_count=3,
        updated_count=1,
        deleted_count=0,
    )
    rows = await service.list_page(db_session, source_id=source_id, limit=10)
    assert len(rows) == 1
    assert rows[0].outcome == SyncRunOutcome.SUCCESS
    assert rows[0].created_count == 3
    assert rows[0].updated_count == 1
    assert rows[0].error is None


async def test_cleanup_deletes_old_sync_runs(
    db_session: AsyncSession, frozen_clock: FrozenClock, integration_settings: Settings
) -> None:
    runtime = RuntimeSettings.defaults()
    source_id = await _seed_source(db_session, runtime, integration_settings.app_secret)
    service = ExternalSyncRunService(clock=frozen_clock)
    old = await service.record(
        db_session,
        source_id=source_id,
        started_at=frozen_clock.now() - timedelta(days=1),
        finished_at=frozen_clock.now() - timedelta(days=1),
        outcome=SyncRunOutcome.FAILURE,
        error="boom",
        created_count=0,
        updated_count=0,
        deleted_count=2,
    )
    fresh = await service.record(
        db_session,
        source_id=source_id,
        started_at=frozen_clock.now(),
        finished_at=frozen_clock.now(),
        outcome=SyncRunOutcome.SUCCESS,
        created_count=1,
    )
    old_id, fresh_id = old.id, fresh.id
    stats = await CleanupService(clock=frozen_clock).purge(
        db_session,
        now=frozen_clock.now(),
        journal_days=90,
        tombstone_days=90,
        audit_log_days=180,
        sync_run_history_days=0,
    )
    assert stats.sync_run_history_deleted >= 1
    assert await db_session.get(ExternalSyncRun, old_id) is None
    kept = await db_session.get(ExternalSyncRun, fresh_id)
    assert kept is not None
    assert kept.outcome == SyncRunOutcome.SUCCESS


def test_admin_sync_runs_paginate_and_filter(
    api_client: TestClient,
    admin_account: tuple[str, str],
    integration_settings: Settings,
) -> None:
    import asyncio

    headers = login(api_client, admin_account)
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)

    async def _seed() -> int:
        async with session_scope(factory) as session:
            source_id = await _seed_source(
                session, RuntimeSettings.defaults(), integration_settings.app_secret
            )
            now = get_clock().now()
            runs = ExternalSyncRunService()
            for index in range(3):
                await runs.record(
                    session,
                    source_id=source_id,
                    started_at=now - timedelta(seconds=index),
                    finished_at=now - timedelta(seconds=index),
                    outcome=SyncRunOutcome.SUCCESS if index != 1 else SyncRunOutcome.FAILURE,
                    created_count=index,
                    updated_count=0,
                    deleted_count=index,
                    error=None if index != 1 else "remote 500",
                )
            return source_id

    async def _seed_and_close() -> int:
        try:
            return await _seed()
        finally:
            await engine.dispose()

    source_id = asyncio.run(_seed_and_close())
    listed = api_client.get(
        "/api/v1/admin/sync-runs",
        params={"source_id": source_id, "limit": 2},
        headers=headers,
    )
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert len(body["items"]) == 2
    assert body["next_cursor"]
    assert all(item["source_id"] == source_id for item in body["items"])
    page2 = api_client.get(
        "/api/v1/admin/sync-runs",
        params={"source_id": source_id, "limit": 2, "cursor": body["next_cursor"]},
        headers=headers,
    )
    assert page2.status_code == 200, page2.text
    ids = {item["id"] for item in body["items"]}
    ids2 = {item["id"] for item in page2.json()["items"]}
    assert ids.isdisjoint(ids2)
    failed = api_client.get(
        "/api/v1/admin/sync-runs",
        params={"source_id": source_id, "outcome": "failure"},
        headers=headers,
    )
    assert failed.status_code == 200
    items = failed.json()["items"]
    assert items
    assert all(item["outcome"] == "failure" for item in items)
    assert all(item["error"] is None for item in items)


def test_admin_sync_runs_gate(api_client: TestClient, api_account: tuple[str, str]) -> None:
    assert api_client.get("/api/v1/admin/sync-runs").status_code == 401
    login(api_client, api_account)
    denied = api_client.get("/api/v1/admin/sync-runs")
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "permission_denied"
