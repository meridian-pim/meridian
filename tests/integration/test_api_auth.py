"""REST 登录 / 注销 / 当前用户。"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from meridian.core.config import Settings
from meridian.db.models.audit import AuditLog
from meridian.db.session import create_engine, create_session_factory, session_scope
from tests.integration.conftest import csrf_headers

pytestmark = pytest.mark.integration


def test_login_me_logout(api_client: TestClient, api_account: tuple[str, str]) -> None:
    username, password = api_account
    login = api_client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert login.status_code == 200, login.text
    body = login.json()
    assert body["user"]["username"] == username
    assert body["csrf_token"]
    assert api_client.cookies.get("meridian_session")
    me = api_client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["username"] == username
    logged_out = api_client.post("/api/v1/auth/logout", headers=csrf_headers(api_client))
    assert logged_out.status_code == 204
    assert api_client.get("/api/v1/auth/me").status_code == 401


def test_logout_revokes_copied_session_cookie(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    username, password = api_account
    login = api_client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert login.status_code == 200, login.text
    stolen = api_client.cookies.get("meridian_session")
    assert stolen
    logged_out = api_client.post("/api/v1/auth/logout", headers=csrf_headers(api_client))
    assert logged_out.status_code == 204
    api_client.cookies.set("meridian_session", stolen)
    assert api_client.get("/api/v1/auth/me").status_code == 401


def test_login_wrong_password_is_401(api_client: TestClient, api_account: tuple[str, str]) -> None:
    username, _password = api_account
    response = api_client.post(
        "/api/v1/auth/login", json={"username": username, "password": "nope"}
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "authentication_failed"


def test_mutating_without_csrf_is_403(api_client: TestClient, api_account: tuple[str, str]) -> None:
    username, password = api_account
    assert (
        api_client.post(
            "/api/v1/auth/login", json={"username": username, "password": password}
        ).status_code
        == 200
    )
    response = api_client.post("/api/v1/auth/logout")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "permission_denied"


async def test_patch_me_persists_calendar_overlap_mode_and_audits_field(
    api_client: TestClient,
    api_account: tuple[str, str],
    integration_settings: Settings,
) -> None:
    username, password = api_account
    login = api_client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert login.status_code == 200, login.text
    user_id = login.json()["user"]["id"]
    assert login.json()["user"]["calendar_overlap_mode"] == "overlay"

    updated = api_client.patch(
        "/api/v1/me",
        json={"calendar_overlap_mode": "separate"},
        headers=csrf_headers(api_client),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["user"]["calendar_overlap_mode"] == "separate"
    current = api_client.get("/api/v1/auth/me")
    assert current.json()["user"]["calendar_overlap_mode"] == "separate"

    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    try:
        async with session_scope(factory) as session:
            audit = await session.scalar(
                select(AuditLog)
                .where(
                    AuditLog.action == "profile.updated",
                    AuditLog.user_id == user_id,
                )
                .order_by(AuditLog.id.desc())
                .limit(1)
            )
        assert audit is not None
        assert audit.detail["fields"] == ["calendar_overlap_mode"]
    finally:
        await engine.dispose()


async def test_failed_login_writes_audit(
    api_client: TestClient,
    api_account: tuple[str, str],
    integration_settings: Settings,
) -> None:
    username, _password = api_account
    assert (
        api_client.post(
            "/api/v1/auth/login", json={"username": username, "password": "nope"}
        ).status_code
        == 401
    )
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    try:
        async with session_scope(factory) as session:
            rows = list(
                (
                    await session.scalars(select(AuditLog).where(AuditLog.action == "login.failed"))
                ).all()
            )
        assert any(row.detail.get("username") == username.lower() for row in rows)
    finally:
        await engine.dispose()


def test_openapi_lists_rest_and_error_codes(api_client: TestClient) -> None:
    spec = api_client.get("/api/openapi.json")
    assert spec.status_code == 200, spec.text
    paths = spec.json()["paths"]
    assert "/api/v1/search" in paths
    assert "/api/v1/events" in paths
    assert "/api/v1/tasks" in paths
    assert "/api/v1/contacts" in paths
    search = paths["/api/v1/search"]["get"]
    assert search.get("summary")
    assert "401" in search["responses"]
    assert "429" in search["responses"]
    assert "400" in search["responses"]


def test_expected_session_user_prevents_cross_account_access(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    username, password = api_account
    login = api_client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert login.status_code == 200
    user_id = login.json()["user"]["id"]
    assert (
        api_client.get(
            "/api/v1/auth/me", headers={"X-Meridian-Expected-User": str(user_id)}
        ).status_code
        == 200
    )
    wrong = {"X-Meridian-Expected-User": str(user_id + 1)}
    assert api_client.get("/api/v1/auth/me", headers=wrong).status_code == 401
    assert (
        api_client.get(f"/api/v1/contacts/1/photo?_meridian_user={user_id + 1}").status_code == 401
    )
    assert (
        api_client.patch(
            "/api/v1/me",
            json={"display_name": "不应保存"},
            headers={**csrf_headers(api_client), **wrong},
        ).status_code
        == 401
    )
    assert api_client.get("/api/v1/auth/me").json()["user"]["display_name"] != "不应保存"
