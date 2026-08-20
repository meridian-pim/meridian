"""DAV 调试日志：开关、管理端读 API、凭证隔离、保留策略。"""

from __future__ import annotations

import base64
import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import FrozenClock
from meridian.core.config import Settings
from meridian.db.models.dav_request_log import DavRequestLog
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.dav_debug.service import BODY_CAP_BYTES, TRUNCATION_MARKER
from meridian.domain.maintenance.service import CleanupService
from meridian.domain.users.service import UserService
from tests.conftest import TEST_USER_TZID
from tests.integration.conftest import login

pytestmark = pytest.mark.integration

_PROPFIND = (
    b'<?xml version="1.0" encoding="utf-8"?>'
    b'<D:propfind xmlns:D="DAV:"><D:prop><D:displayname/></D:prop></D:propfind>'
)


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
async def dav_user(integration_settings: Settings, migrated_database: None) -> tuple[int, str, str]:
    del migrated_database
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    username = f"dav-{uuid.uuid4().hex[:12]}"
    try:
        async with session_scope(factory) as session:
            users = UserService()
            user = await users.create_user(
                session,
                username=username,
                password="login-pw",
                tzid=TEST_USER_TZID,
                runtime=RuntimeSettings.defaults(),
            )
            created = await users.create_dav_password(session, username=username, label="debug-log")
            return user.id, username, created.password
    finally:
        await engine.dispose()


def _restore_debug(client: TestClient, headers: dict[str, str]) -> None:
    response = client.patch(
        "/api/v1/admin/settings",
        json={"items": [{"key": "dav.debug_log", "unset": True}]},
        headers=headers,
    )
    assert response.status_code == 200, response.text


def _enable_debug(client: TestClient, headers: dict[str, str]) -> None:
    response = client.patch(
        "/api/v1/admin/settings",
        json={"items": [{"key": "dav.debug_log", "value": True}]},
        headers=headers,
    )
    assert response.status_code == 200, response.text


def _basic(username: str, password: str) -> dict[str, str]:
    token = base64.b64encode(f"{username}:{password}".encode()).decode("ascii")
    return {"Authorization": f"Basic {token}"}


def _propfind(client: TestClient, username: str, password: str, body: bytes = _PROPFIND) -> None:
    response = client.request(
        "PROPFIND",
        "/dav/",
        headers={**_basic(username, password), "Depth": "0", "Content-Type": "application/xml"},
        content=body,
    )
    assert response.status_code in {207, 401, 403}, response.text


async def test_dav_request_log_table_exists(db_session: AsyncSession) -> None:
    await db_session.execute(
        text(
            "SELECT id, user_id, method, path, depth, status_code, duration_ms,"
            " request_body, response_body, user_agent, created_at"
            " FROM dav_request_log WHERE false"
        )
    )


async def test_nothing_written_when_debug_log_false(
    api_client: TestClient,
    admin_account: tuple[str, str],
    dav_user: tuple[int, str, str],
    integration_settings: Settings,
) -> None:
    _user_id, username, dav_password = dav_user
    headers = login(api_client, admin_account)
    _restore_debug(api_client, headers)
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    try:
        async with session_scope(factory) as session:
            before = int(await session.scalar(select(func.count()).select_from(DavRequestLog)) or 0)
        _propfind(api_client, username, dav_password)
        async with session_scope(factory) as session:
            after = int(await session.scalar(select(func.count()).select_from(DavRequestLog)) or 0)
        assert after == before
    finally:
        await engine.dispose()


async def test_admin_endpoint_paginates_and_hides_credentials(
    api_client: TestClient,
    admin_account: tuple[str, str],
    dav_user: tuple[int, str, str],
) -> None:
    user_id, username, dav_password = dav_user
    headers = login(api_client, admin_account)
    try:
        _enable_debug(api_client, headers)
        _propfind(api_client, username, dav_password)
        oversized = (
            _PROPFIND[: -len(b"</D:propfind>")]
            + b"<!--"
            + (b"Z" * BODY_CAP_BYTES)
            + b"-->"
            + b"</D:propfind>"
        )
        _propfind(api_client, username, dav_password, body=oversized)
        listed = api_client.get(
            "/api/v1/admin/dav-requests",
            params={"limit": 1, "method": "PROPFIND", "user_id": user_id},
            headers=headers,
        )
        assert listed.status_code == 200, listed.text
        body = listed.json()
        assert body["items"]
        first = body["items"][0]
        assert first["method"] == "PROPFIND"
        assert first["path"] == "/dav/"
        assert first["depth"] == "0"
        assert first["user_id"] == user_id
        assert first["status_code"] in {207, 401, 403}
        assert isinstance(first["duration_ms"], int)
        assert first["request_body"].endswith(TRUNCATION_MARKER)
        blob = str(body)
        basic = base64.b64encode(f"{username}:{dav_password}".encode()).decode("ascii")
        assert dav_password not in blob
        assert basic not in blob
        assert "Authorization" not in blob
        cursor = body["next_cursor"]
        assert cursor
        page2 = api_client.get(
            "/api/v1/admin/dav-requests",
            params={"limit": 1, "cursor": cursor, "method": "PROPFIND", "user_id": user_id},
            headers=headers,
        )
        assert page2.status_code == 200, page2.text
        if page2.json()["items"]:
            assert page2.json()["items"][0]["id"] != first["id"]
        filtered = api_client.get(
            "/api/v1/admin/dav-requests",
            params={"path": "/dav/", "status_code": first["status_code"]},
            headers=headers,
        )
        assert filtered.status_code == 200
        assert all("/dav/" in item["path"] for item in filtered.json()["items"])
    finally:
        _restore_debug(api_client, headers)


def test_admin_dav_requests_forbidden_when_debug_off(
    api_client: TestClient, admin_account: tuple[str, str]
) -> None:
    headers = login(api_client, admin_account)
    _restore_debug(api_client, headers)
    response = api_client.get("/api/v1/admin/dav-requests", headers=headers)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "permission_denied"


def test_admin_dav_requests_anonymous_is_401(api_client: TestClient) -> None:
    response = api_client.get("/api/v1/admin/dav-requests")
    assert response.status_code == 401


async def test_cleanup_deletes_old_dav_request_log(
    db_session: AsyncSession, frozen_clock: FrozenClock
) -> None:
    old = DavRequestLog(
        user_id=None,
        method="OPTIONS",
        path="/dav/",
        depth=None,
        status_code=200,
        duration_ms=1,
        request_body="",
        response_body="",
        user_agent=None,
        created_at=frozen_clock.now() - timedelta(days=1),
    )
    fresh = DavRequestLog(
        user_id=None,
        method="OPTIONS",
        path="/dav/",
        depth=None,
        status_code=200,
        duration_ms=1,
        request_body="",
        response_body="",
        user_agent=None,
        created_at=frozen_clock.now(),
    )
    db_session.add_all([old, fresh])
    await db_session.flush()
    old_id, fresh_id = old.id, fresh.id
    stats = await CleanupService(clock=frozen_clock).purge(
        db_session,
        now=frozen_clock.now(),
        journal_days=90,
        tombstone_days=90,
        audit_log_days=180,
        dav_debug_log_days=0,
    )
    assert stats.dav_debug_log_deleted >= 1
    assert await db_session.get(DavRequestLog, old_id) is None
    kept = await db_session.get(DavRequestLog, fresh_id)
    assert kept is not None
