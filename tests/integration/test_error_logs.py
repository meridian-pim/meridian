"""管理端进程错误日志：入库阈值、列表筛选、清理。"""

from __future__ import annotations

import asyncio
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import FrozenClock
from meridian.core.config import Settings
from meridian.core.logging import (
    bind_error_log_session_factory,
    configure_logging,
    flush_pending_error_logs,
    get_logger,
)
from meridian.db.models.error_log import ErrorLog
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.error_log.crashes import CrashJournal
from meridian.domain.error_log.service import ErrorLogService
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


async def test_error_log_threshold_persists_error_not_info(
    integration_settings: Settings, migrated_database: None
) -> None:
    del migrated_database
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    marker = f"err-threshold-{uuid.uuid4().hex[:10]}"
    try:
        bind_error_log_session_factory(factory)
        configure_logging(log_level="DEBUG", log_format="json", error_log_level="ERROR")
        log = get_logger("meridian.tests.error_log")
        log.info("meridian.tests.error_log.info", marker=marker)
        log.error("meridian.tests.error_log.error", marker=marker, request_id="req-1")
        await flush_pending_error_logs()
        async with session_scope(factory) as session:
            rows = list(
                (
                    await session.scalars(
                        select(ErrorLog).where(ErrorLog.event == "meridian.tests.error_log.error")
                    )
                ).all()
            )
            assert len(rows) >= 1
            row = next(item for item in rows if item.fields.get("marker") == marker)
            assert row.level == "ERROR"
            assert row.source == "system"
            assert row.request_id == "req-1"
            info_rows = list(
                (
                    await session.scalars(
                        select(ErrorLog).where(ErrorLog.event == "meridian.tests.error_log.info")
                    )
                ).all()
            )
            assert not any(item.fields.get("marker") == marker for item in info_rows)
    finally:
        bind_error_log_session_factory(None)
        await engine.dispose()


def test_admin_error_logs_lists_and_filters(
    api_client: TestClient,
    admin_account: tuple[str, str],
    integration_settings: Settings,
) -> None:
    headers = login(api_client, admin_account)
    marker = f"filter-{uuid.uuid4().hex[:10]}"

    async def _seed() -> None:
        engine = create_engine(integration_settings)
        factory = create_session_factory(engine)
        try:
            async with session_scope(factory) as session:
                svc = ErrorLogService()
                for event, fields in (
                    ("meridian.sync.remote_error", {"error": marker}),
                    ("meridian.jobs.worker.failed", {"job": "external_sync"}),
                ):
                    await svc.record(
                        session,
                        level="ERROR",
                        source="system",
                        event=event,
                        fields=fields,
                        message=f"private {marker}",
                    )
                await svc.record(
                    session,
                    level="ERROR",
                    logger_name="meridian.tests",
                    event="meridian.tests.system_boom",
                    message=f"system {marker}",
                    source="system",
                    request_id="r1",
                )
                await svc.record(
                    session,
                    level="WARNING",
                    logger_name="meridian.plugins.example",
                    event="meridian.tests.plugin_warn",
                    message=f"plugin {marker}",
                    source="plugin",
                    plugin_id="example",
                    job_name="plugin.example.tick",
                    run_id=42,
                )
        finally:
            await engine.dispose()

    asyncio.run(_seed())

    listed = api_client.get(
        "/api/v1/admin/error-logs",
        params={"q": marker, "limit": 20},
        headers=headers,
    )
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert len(body["items"]) == 2

    by_source = api_client.get(
        "/api/v1/admin/error-logs",
        params={"source": "plugin", "q": marker},
        headers=headers,
    )
    assert by_source.status_code == 200
    plugin_items = by_source.json()["items"]
    assert len(plugin_items) == 1
    assert plugin_items[0]["plugin_id"] == "example"
    assert plugin_items[0]["job_name"] == "plugin.example.tick"
    assert plugin_items[0]["run_id"] == 42

    by_level = api_client.get(
        "/api/v1/admin/error-logs",
        params={"level": "ERROR", "q": marker},
        headers=headers,
    )
    assert by_level.status_code == 200
    assert len(by_level.json()["items"]) == 1
    assert by_level.json()["items"][0]["source"] == "system"

    page = api_client.get(
        "/api/v1/admin/error-logs",
        params={"q": marker, "limit": 1},
        headers=headers,
    )
    assert page.status_code == 200
    assert page.json()["next_cursor"]
    second = api_client.get(
        "/api/v1/admin/error-logs",
        params={"q": marker, "limit": 1, "cursor": page.json()["next_cursor"]},
        headers=headers,
    )
    assert second.status_code == 200
    assert len(second.json()["items"]) == 1
    assert page.json()["items"][0]["id"] != second.json()["items"][0]["id"]


def test_admin_error_logs_anonymous_is_401(api_client: TestClient) -> None:
    response = api_client.get("/api/v1/admin/error-logs")
    assert response.status_code == 401


def test_admin_error_logs_non_admin_is_403(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    login(api_client, api_account)
    response = api_client.get("/api/v1/admin/error-logs")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "permission_denied"


async def test_cleanup_deletes_old_error_log(
    db_session: AsyncSession, frozen_clock: FrozenClock
) -> None:
    svc = ErrorLogService(clock=frozen_clock)
    old = await svc.record(
        db_session,
        level="ERROR",
        event="old.error",
        source="system",
        created_at=frozen_clock.now() - timedelta(days=1),
    )
    fresh = await svc.record(
        db_session,
        level="ERROR",
        event="fresh.error",
        source="system",
        created_at=frozen_clock.now(),
    )
    old_id, fresh_id = old.id, fresh.id
    stats = await CleanupService(clock=frozen_clock).purge(
        db_session,
        now=frozen_clock.now(),
        journal_days=90,
        tombstone_days=90,
        audit_log_days=180,
        error_log_days=0,
    )
    assert stats.error_log_deleted >= 1
    assert await db_session.get(ErrorLog, old_id) is None
    kept = await db_session.get(ErrorLog, fresh_id)
    assert kept is not None


def test_crash_report_access_and_request_failure(
    api_app: FastAPI, api_account: tuple[str, str], admin_account: tuple[str, str], tmp_path: Path
) -> None:
    with pytest.raises(RuntimeError), CrashJournal(tmp_path).monitor():
        raise RuntimeError("do-not-copy-private-message")

    @api_app.get("/test-request-error")
    def request_error() -> None:
        raise RuntimeError("ordinary 500")

    url = "/api/v1/admin/crash-reports"
    with CrashJournal(tmp_path).monitor() as journal:
        api_app.state.crash_journal = journal
        (record,) = journal.reports()
        detail_url = f"{url}/{record.id}"
        with TestClient(api_app, raise_server_exceptions=False) as client:
            assert client.get("/test-request-error").status_code == 500
            for endpoint in (url, detail_url):
                assert client.get(endpoint).status_code == 401
            login(client, api_account)
            for endpoint in (url, detail_url):
                assert client.get(endpoint).status_code == 403
            client.cookies.clear()
            login(client, admin_account)
            result = client.get(url)
            assert result.headers["cache-control"] == "no-store"
            assert result.json()["available"] is True
            (summary,) = result.json()["items"]
            assert summary["id"] == str(record.id) and "stack" not in summary
            detail = client.get(detail_url)
            assert detail.headers["cache-control"] == "no-store"
            assert detail.json()["exception_type"] == "RuntimeError"
            assert "do-not-copy" not in detail.text
            assert client.get(f"{url}/{uuid.uuid4()}").status_code == 404
            assert client.get(f"{url}/bad-id").status_code == 422
            assert client.get(url, params={"cursor": "bad"}).status_code == 400
            assert (
                client.get(url, headers={"Authorization": "Bearer mra_synthetic"}).status_code
                == 401
            )
            assert journal.reports() == [record]
            with pytest.raises(ValueError), CrashJournal(tmp_path).monitor():
                raise ValueError
            first = client.get(url, params={"limit": 1}).json()
            assert len(first["items"]) == 1 and first["next_cursor"]
            last = client.get(url, params={"cursor": first["next_cursor"]}).json()
            assert last["items"] == [summary] and last["next_cursor"] is None
    assert len(journal.reports()) == 2
