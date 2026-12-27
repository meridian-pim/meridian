"""账号历史与回滚。"""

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


def test_personal_data_never_inherits_admin_access(
    api_client: TestClient,
    admin_account: tuple[str, str],
    api_account: tuple[str, str],
    other_api_account: tuple[str, str],
) -> None:
    """同一客户端切换三种身份，覆盖活跃数据和墓碑的读写隔离。"""
    client = api_client
    assert client.get("/api/v1/me/collections").status_code == 401
    headers = login(client, api_account)
    created = client.post("/api/v1/calendars", headers=headers, json={"name": "Private"})
    assert created.status_code == 201, created.text
    cid = created.json()["id"]
    mine = client.get("/api/v1/me/collections").json()["items"]
    owner = next(row["user_id"] for row in mine if row["id"] == cid)
    event = client.post(
        "/api/v1/events",
        headers=headers,
        json={
            "calendar_id": cid,
            "summary": "Private meeting",
            "dtstart": "2026-09-07T09:00:00+08:00",
            "dtend": "2026-09-07T10:00:00+08:00",
            "time_type": "zoned",
            "tzid": "Asia/Shanghai",
        },
    )
    assert event.status_code == 201, event.text
    rid = event.json()["id"]
    history = client.get("/api/v1/me/history").json()["items"]
    version = next(row["version_no"] for row in history if row["resource_id"] == rid)
    resource = f"/resources/{rid}"
    restore = f"/history/{rid}/{version}/restore"
    collection = f"/collections/{cid}"
    assert "Private meeting" in client.get("/api/v1/me" + resource).json()["raw_ical"]
    assert client.post("/api/v1/me" + restore, headers=headers).status_code == 200
    assert client.get("/api/v1/admin" + resource).status_code == 403
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204

    for account in (other_api_account, admin_account):
        headers = login(client, account)
        for prefix in ["me", "admin"] if account == admin_account else ["me"]:
            base = f"/api/v1/{prefix}"
            for path, key in [("/history", "owner_user_id"), ("/collections", "user_id")]:
                listed = client.get(base + path)
                assert listed.status_code == 200
                assert all(row[key] != owner for row in listed.json()["items"])
                assert client.get(base + path, params={key: owner}).json()["items"] == []
            assert client.get(base + resource).status_code == 404
            assert client.post(base + restore, headers=headers).status_code == 404
            assert (
                client.delete(base + collection + "?force=true", headers=headers).status_code == 404
            )
        assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204

    headers = login(client, api_account)
    assert client.get(f"/api/v1/events/{rid}").json()["summary"] == "Private meeting"
    assert client.delete("/api/v1/me" + collection, headers=headers).status_code == 204
    assert "Private meeting" in client.get("/api/v1/me" + resource).json()["raw_ical"]
    assert client.post("/api/v1/me" + restore, headers=headers).status_code == 404
    client.post("/api/v1/auth/logout", headers=headers)
    headers = login(client, admin_account)
    for prefix in ["me", "admin"]:
        base = f"/api/v1/{prefix}"
        denied_raw = client.get(base + resource)
        assert denied_raw.status_code == 404
        assert "collection_id" not in denied_raw.text
        assert "Private meeting" not in denied_raw.text
        assert client.post(base + collection + "/restore", headers=headers).status_code == 404
        rows = client.get(base + "/collections?include_deleted=true").json()["items"]
        assert all(row["id"] != cid for row in rows)
    denied = client.post(
        "/api/v1/admin/jobs",
        json={"name": "external_sync", "payload": {"source_id": 1, "force": True}},
        headers=headers,
    )
    assert denied.status_code == 403
    client.post("/api/v1/auth/logout", headers=headers)
    headers = login(client, api_account)
    assert client.post("/api/v1/me" + collection + "/restore", headers=headers).status_code == 200
    assert client.get(f"/api/v1/events/{rid}").status_code == 200
