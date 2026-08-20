"""管理端全局历史与回滚。"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from meridian.core.config import Settings
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.domain.app_settings.runtime import RuntimeSettings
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


def _calendar_id(client: TestClient) -> int:
    calendars = client.get("/api/v1/calendars").json()["items"]
    return int(
        next(item["id"] for item in calendars if item["slug"] == "calendar" and item["writable"])
    )


def test_admin_history_list_filter_and_restore(
    api_client: TestClient, admin_account: tuple[str, str]
) -> None:
    headers = login(api_client, admin_account)
    calendar_id = _calendar_id(api_client)
    summary = f"AdminHist {uuid.uuid4().hex[:8]}"
    created = api_client.post(
        "/api/v1/events",
        json={
            "calendar_id": calendar_id,
            "summary": summary,
            "dtstart": "2026-09-07T09:00:00+08:00",
            "dtend": "2026-09-07T10:00:00+08:00",
            "time_type": "zoned",
            "tzid": "Asia/Shanghai",
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    resource_id = int(created.json()["id"])
    uid = created.json()["uid"]

    listed = api_client.get(
        "/api/v1/admin/history",
        params={"kind": "event", "source": "rest", "limit": 50},
    )
    assert listed.status_code == 200, listed.text
    items = listed.json()["items"]
    assert items
    assert all(item["kind"] == "event" for item in items)
    assert all(item["source"] == "rest" for item in items)
    assert all("raw_data" not in item for item in items)
    assert all("content_hash" not in item for item in items)
    target = next(item for item in items if item["resource_id"] == resource_id)
    assert target["change_type"] == "create"
    assert target["uid"] == uid
    assert target["owner_username"] == admin_account[0]
    assert target["title"] == summary
    assert target["deleted"] is False

    restored = api_client.post(
        f"/api/v1/admin/history/{resource_id}/{target['version_no']}/restore",
        headers=headers,
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["uid"] == uid
    assert restored.json()["etag"]

    after = api_client.get(
        "/api/v1/admin/history",
        params={"kind": "event", "change_type": "restore", "limit": 20},
    )
    assert after.status_code == 200
    assert any(item["resource_id"] == resource_id for item in after.json()["items"])

    page = api_client.get("/api/v1/admin/history", params={"limit": 1})
    assert page.json()["next_cursor"]


def test_admin_history_gate(api_client: TestClient, api_account: tuple[str, str]) -> None:
    assert api_client.get("/api/v1/admin/history").status_code == 401
    login(api_client, api_account)
    denied = api_client.get("/api/v1/admin/history")
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "permission_denied"
