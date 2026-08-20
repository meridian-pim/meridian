"""管理端单资源查看器：原文、ETag、版本数、鉴权与审计。"""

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


def test_admin_resource_viewer_returns_raw_and_writes_audit(
    api_client: TestClient, admin_account: tuple[str, str]
) -> None:
    headers = login(api_client, admin_account)
    summary = f"RawView {uuid.uuid4().hex[:8]}"
    created = api_client.post(
        "/api/v1/events",
        json={
            "calendar_id": _calendar_id(api_client),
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
    etag = created.json()["etag"]

    viewed = api_client.get(f"/api/v1/admin/resources/{resource_id}", headers=headers)
    assert viewed.status_code == 200, viewed.text
    body = viewed.json()
    assert body["id"] == resource_id
    assert body["uid"] == uid
    assert body["etag"] == etag
    assert body["version_count"] >= 1
    assert body["raw_vcard"] is None
    assert body["raw_ical"] is not None
    assert uid in body["raw_ical"]
    assert summary in body["raw_ical"]
    assert "BEGIN:VCALENDAR" in body["raw_ical"]
    assert body["component_type"] == "VEVENT"
    assert body["deleted_at"] is None

    audit = api_client.get(
        "/api/v1/admin/audit",
        params={"action": "resources.view", "target_type": "dav_resource"},
        headers=headers,
    )
    assert audit.status_code == 200, audit.text
    assert any(item["target_id"] == resource_id for item in audit.json()["items"])


def test_admin_resource_viewer_forbidden_for_non_admin(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    created = api_client.post(
        "/api/v1/events",
        json={
            "calendar_id": _calendar_id(api_client),
            "summary": "Secret",
            "dtstart": "2026-09-07T09:00:00+08:00",
            "dtend": "2026-09-07T10:00:00+08:00",
            "time_type": "zoned",
            "tzid": "Asia/Shanghai",
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    resource_id = int(created.json()["id"])
    denied = api_client.get(f"/api/v1/admin/resources/{resource_id}", headers=headers)
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "permission_denied"


def test_admin_resource_viewer_anonymous_is_401(api_client: TestClient) -> None:
    assert api_client.get("/api/v1/admin/resources/1").status_code == 401
