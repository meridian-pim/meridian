"""管理端审计日志。"""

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


def test_admin_audit_lists_and_filters(
    api_client: TestClient, admin_account: tuple[str, str]
) -> None:
    headers = login(api_client, admin_account)
    created = api_client.post(
        "/api/v1/admin/users",
        json={"username": f"aud-{uuid.uuid4().hex[:10]}", "password": "password1"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    user_id = int(created.json()["id"])

    listed = api_client.get("/api/v1/admin/audit", params={"action": "users.create", "limit": 20})
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert body["items"]
    assert all(item["action"] == "users.create" for item in body["items"])
    assert any(item["target_id"] == user_id for item in body["items"])
    blob = str(body)
    assert "password_hash" not in blob
    assert "password1" not in blob

    page = api_client.get("/api/v1/admin/audit", params={"limit": 1})
    assert page.status_code == 200
    assert page.json()["next_cursor"]
    second = api_client.get(
        "/api/v1/admin/audit",
        params={"limit": 1, "cursor": page.json()["next_cursor"]},
    )
    assert second.status_code == 200
    if second.json()["items"]:
        assert page.json()["items"][0]["id"] != second.json()["items"][0]["id"]


def test_admin_audit_anonymous_is_401(api_client: TestClient) -> None:
    response = api_client.get("/api/v1/admin/audit")
    assert response.status_code == 401


def test_admin_audit_non_admin_is_403(api_client: TestClient, api_account: tuple[str, str]) -> None:
    login(api_client, api_account)
    response = api_client.get("/api/v1/admin/audit")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "permission_denied"
