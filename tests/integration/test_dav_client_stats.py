"""DAV 客户端访问聚合：计数、刷盘、Client Profile、基数、失败隔离、保留。"""

from __future__ import annotations

import base64
import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import FrozenClock, get_clock
from meridian.core.config import Settings
from meridian.db.models.dav_client_stats import DavClientStats
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.dav_clients.service import (
    MAX_CARDINALITY,
    OVERFLOW_UA,
    DavClientStatsService,
)
from meridian.domain.maintenance.service import CleanupService
from meridian.domain.users.service import UserService
from tests.conftest import TEST_USER_TZID
from tests.integration.conftest import login

pytestmark = pytest.mark.integration

_PROPFIND = (
    b'<?xml version="1.0" encoding="utf-8"?>'
    b'<D:propfind xmlns:D="DAV:"><D:prop><D:displayname/></D:prop></D:propfind>'
)
_APPLE_UA = "iOS/18.4 (iPhone) dataaccessd/1.0"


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


@pytest.fixture
async def dav_user(integration_settings: Settings, migrated_database: None) -> tuple[str, str]:
    del migrated_database
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    username = f"dav-{uuid.uuid4().hex[:12]}"
    try:
        async with session_scope(factory) as session:
            users = UserService()
            await users.create_user(
                session,
                username=username,
                password="login-pw",
                tzid=TEST_USER_TZID,
                runtime=RuntimeSettings.defaults(),
            )
            created = await users.create_dav_password(session, username=username, label="stats")
            return username, created.password
    finally:
        await engine.dispose()


def _basic(username: str, password: str) -> dict[str, str]:
    token = base64.b64encode(f"{username}:{password}".encode()).decode("ascii")
    return {"Authorization": f"Basic {token}"}


def _propfind(
    client: TestClient,
    username: str,
    password: str,
    *,
    user_agent: str,
    times: int = 1,
) -> None:
    headers = {
        **_basic(username, password),
        "Depth": "0",
        "Content-Type": "application/xml",
        "User-Agent": user_agent,
    }
    for _ in range(times):
        response = client.request("PROPFIND", "/dav/", headers=headers, content=_PROPFIND)
        assert response.status_code in {207, 401, 403}, response.text


def _item_for_ua(body: dict[str, object], user_agent: str) -> dict[str, object]:
    items = body["items"]
    assert isinstance(items, list)
    for item in items:
        assert isinstance(item, dict)
        if item.get("user_agent") == user_agent:
            return item
    raise AssertionError(f"missing user-agent {user_agent}: {items}")


async def test_counts_survive_flush_and_report_profile(
    api_client: TestClient,
    admin_account: tuple[str, str],
    dav_user: tuple[str, str],
) -> None:
    username, dav_password = dav_user
    ua = f"Apple/{uuid.uuid4().hex} {_APPLE_UA}"
    headers = login(api_client, admin_account)
    _propfind(api_client, username, dav_password, user_agent=ua, times=2)
    first = api_client.get("/api/v1/admin/dav-clients", params={"limit": 200}, headers=headers)
    assert first.status_code == 200, first.text
    row = _item_for_ua(first.json(), ua)
    assert row["request_count"] == 2
    assert row["client_profile"] == "apple"
    _propfind(api_client, username, dav_password, user_agent=ua, times=3)
    second = api_client.get("/api/v1/admin/dav-clients", params={"limit": 200}, headers=headers)
    assert second.status_code == 200, second.text
    row = _item_for_ua(second.json(), ua)
    assert row["request_count"] == 5
    assert row["last_seen_at"]


def test_aggregation_failure_does_not_fail_dav(
    api_client: TestClient,
    dav_user: tuple[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    username, dav_password = dav_user

    def _boom(_ua: str | None) -> None:
        raise RuntimeError("aggregator down")

    monkeypatch.setattr("meridian.dav.middleware.record_hit", _boom)
    _propfind(
        api_client,
        username,
        dav_password,
        user_agent=f"fail/{uuid.uuid4().hex}",
    )


async def test_cardinality_cannot_grow_without_bound(db_session: AsyncSession) -> None:
    instant = get_clock().now()
    hits = {
        f"rand/{index:04d}/{uuid.uuid4().hex}": (1, instant)
        for index in range(MAX_CARDINALITY + 80)
    }
    await DavClientStatsService().apply_hits(db_session, hits)
    count = int(await db_session.scalar(select(func.count()).select_from(DavClientStats)) or 0)
    assert count <= MAX_CARDINALITY
    overflow = await db_session.get(DavClientStats, OVERFLOW_UA)
    assert overflow is not None
    assert overflow.request_count >= 80


async def test_cleanup_prunes_stale_client_stats(
    db_session: AsyncSession, frozen_clock: FrozenClock
) -> None:
    old = DavClientStats(
        user_agent=f"old/{uuid.uuid4().hex}",
        request_count=3,
        last_seen_at=frozen_clock.now() - timedelta(days=1),
    )
    fresh = DavClientStats(
        user_agent=f"fresh/{uuid.uuid4().hex}",
        request_count=4,
        last_seen_at=frozen_clock.now(),
    )
    db_session.add_all([old, fresh])
    await db_session.flush()
    old_ua, fresh_ua = old.user_agent, fresh.user_agent
    stats = await CleanupService(clock=frozen_clock).purge(
        db_session,
        now=frozen_clock.now(),
        journal_days=90,
        tombstone_days=90,
        audit_log_days=180,
        client_stats_days=0,
    )
    assert stats.client_stats_deleted >= 1
    assert await db_session.get(DavClientStats, old_ua) is None
    kept = await db_session.get(DavClientStats, fresh_ua)
    assert kept is not None


def test_dav_clients_non_admin_is_403(api_client: TestClient, api_account: tuple[str, str]) -> None:
    headers = login(api_client, api_account)
    response = api_client.get("/api/v1/admin/dav-clients", headers=headers)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "permission_denied"
