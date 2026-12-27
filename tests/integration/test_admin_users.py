"""管理端用户与 DAV / MCP 凭证。"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from meridian.core.config import Settings
from meridian.core.errors import InvalidPayloadError
from meridian.db.models.audit import AuditLog
from meridian.db.models.user import User
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.users.service import UserService
from tests.conftest import TEST_USER_TZID
from tests.integration.conftest import csrf_headers, login

pytestmark = pytest.mark.integration

_PASSWORD = "password1"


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


def _create_user(
    client: TestClient,
    headers: dict[str, str],
    *,
    is_admin: bool = False,
    username: str | None = None,
) -> dict[str, Any]:
    name = username or f"u-{uuid.uuid4().hex[:10]}"
    response = client.post(
        "/api/v1/admin/users",
        json={"username": name, "password": _PASSWORD, "is_admin": is_admin},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def _listen_selects(client: TestClient) -> tuple[list[str], Any, Callable[..., Any]]:
    engine = cast(AsyncEngine, cast(Any, client.app).state.engine)
    statements: list[str] = []
    sync_engine = engine.sync_engine

    def before_cursor_execute(
        conn: object,
        cursor: object,
        statement: str,
        parameters: object,
        context: object,
        executemany: bool,
    ) -> None:
        del conn, cursor, parameters, context, executemany
        if statement.lstrip().lower().startswith("select"):
            statements.append(statement)

    event.listen(sync_engine, "before_cursor_execute", before_cursor_execute)
    return statements, sync_engine, before_cursor_execute


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("GET", "/api/v1/admin/users", None),
        ("POST", "/api/v1/admin/users", {"username": "x", "password": _PASSWORD}),
        ("GET", "/api/v1/admin/dav-credentials", None),
        ("GET", "/api/v1/admin/mcp-tokens", None),
        ("GET", "/api/v1/admin/widget-tokens", None),
        ("GET", "/api/v1/admin/audit", None),
        ("GET", "/api/v1/admin/history", None),
        ("GET", "/api/v1/admin/collections", None),
    ],
)
def test_admin_identity_routes_anonymous_is_401(
    api_client: TestClient, method: str, path: str, body: dict[str, Any] | None
) -> None:
    response = api_client.request(method, path, json=body)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "authentication_failed"


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("GET", "/api/v1/admin/users", None),
        ("POST", "/api/v1/admin/users", {"username": "x", "password": _PASSWORD}),
        ("GET", "/api/v1/admin/dav-credentials", None),
        ("GET", "/api/v1/admin/mcp-tokens", None),
        ("GET", "/api/v1/admin/widget-tokens", None),
        ("GET", "/api/v1/admin/audit", None),
        ("GET", "/api/v1/admin/history", None),
        ("GET", "/api/v1/admin/collections", None),
    ],
)
def test_admin_identity_routes_non_admin_is_403(
    api_client: TestClient,
    api_account: tuple[str, str],
    method: str,
    path: str,
    body: dict[str, Any] | None,
) -> None:
    headers = login(api_client, api_account)
    response = api_client.request(method, path, json=body, headers=headers)
    assert response.status_code == 403, response.text
    assert response.json()["error"]["code"] == "permission_denied"


def test_admin_users_crud_and_secret_isolation(
    api_client: TestClient, admin_account: tuple[str, str]
) -> None:
    headers = login(api_client, admin_account)
    created = _create_user(api_client, headers)
    user_id = int(created["id"])
    assert created["is_active"] is True
    assert created["is_admin"] is False
    assert created["dav_credential_count"] == 0
    assert "password" not in created
    assert "password_hash" not in created

    listed = api_client.get("/api/v1/admin/users")
    assert listed.status_code == 200, listed.text
    ids = {item["id"] for item in listed.json()["items"]}
    assert user_id in ids
    blob = json.dumps(listed.json())
    assert "password_hash" not in blob
    assert _PASSWORD not in blob

    # 创建时可提供初始值，此后时区和周起始日由账号本人维护。
    for preferences in ({"default_tzid": "UTC"}, {"week_start": 7}):
        rejected = api_client.patch(
            f"/api/v1/admin/users/{user_id}", json=preferences, headers=headers
        )
        assert rejected.status_code == 422, rejected.text

    patched = api_client.patch(
        f"/api/v1/admin/users/{user_id}",
        json={"display_name": "Patched", "is_active": False},
        headers=headers,
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["display_name"] == "Patched"
    assert patched.json()["is_active"] is False

    reset = api_client.post(
        f"/api/v1/admin/users/{user_id}/password",
        json={"password": "password2"},
        headers=headers,
    )
    assert reset.status_code == 200, reset.text

    deleted = api_client.delete(f"/api/v1/admin/users/{user_id}", headers=headers)
    assert deleted.status_code == 204, deleted.text
    missing = api_client.get(f"/api/v1/admin/users/{user_id}")
    assert missing.status_code == 404


def test_admin_users_list_paginates_and_query_count_does_not_scale(
    api_client: TestClient, admin_account: tuple[str, str]
) -> None:
    headers = login(api_client, admin_account)
    for _ in range(3):
        _create_user(api_client, headers)
    first = api_client.get("/api/v1/admin/users", params={"limit": 2})
    assert first.status_code == 200, first.text
    body = first.json()
    assert len(body["items"]) == 2
    assert body["next_cursor"]
    second = api_client.get(
        "/api/v1/admin/users",
        params={"limit": 2, "cursor": body["next_cursor"]},
    )
    assert second.status_code == 200
    first_ids = {item["id"] for item in body["items"]}
    second_ids = {item["id"] for item in second.json()["items"]}
    assert first_ids.isdisjoint(second_ids)

    for _ in range(10):
        _create_user(api_client, headers)

    def list_selects() -> int:
        statements, target, listener = _listen_selects(api_client)
        try:
            response = api_client.get("/api/v1/admin/users", params={"limit": 10})
        finally:
            event.remove(target, "before_cursor_execute", listener)
        assert response.status_code == 200, response.text
        assert len(response.json()["items"]) == 10
        return len(statements)

    small_n = list_selects()
    for _ in range(4):
        _create_user(api_client, headers)
    large_n = list_selects()
    assert large_n == small_n
    assert small_n <= 6


def test_admin_rejects_self_demotion_and_last_admin_removal(
    api_client: TestClient, admin_account: tuple[str, str]
) -> None:
    headers = login(api_client, admin_account)
    me = api_client.get("/api/v1/auth/me")
    assert me.status_code == 200
    my_id = int(me.json()["user"]["id"])

    self_demote = api_client.patch(
        f"/api/v1/admin/users/{my_id}",
        json={"is_admin": False},
        headers=headers,
    )
    assert self_demote.status_code == 400, self_demote.text
    assert self_demote.json()["error"]["code"] == "invalid_payload"
    assert (
        "管理员" in self_demote.json()["error"]["message"]
        or "自己" in self_demote.json()["error"]["message"]
    )

    self_disable = api_client.patch(
        f"/api/v1/admin/users/{my_id}",
        json={"is_active": False},
        headers=headers,
    )
    assert self_disable.status_code == 400
    self_delete = api_client.delete(f"/api/v1/admin/users/{my_id}", headers=headers)
    assert self_delete.status_code == 400

    other = _create_user(api_client, headers, is_admin=True)
    other_id = int(other["id"])
    still_self = api_client.patch(
        f"/api/v1/admin/users/{my_id}",
        json={"is_admin": False},
        headers=headers,
    )
    assert still_self.status_code == 400, still_self.text
    assert "自己" in still_self.json()["error"]["message"]

    demote_other = api_client.patch(
        f"/api/v1/admin/users/{other_id}",
        json={"is_admin": False},
        headers=headers,
    )
    assert demote_other.status_code == 200, demote_other.text
    assert demote_other.json()["is_admin"] is False


async def test_last_active_admin_cannot_be_removed(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    await db_session.execute(update(User).where(User.is_admin.is_(True)).values(is_admin=False))
    user = await UserService().create_user(
        db_session,
        username=f"solo-{uuid.uuid4().hex[:10]}",
        password="pw",
        tzid=TEST_USER_TZID,
        runtime=runtime_settings,
        is_admin=True,
    )
    with pytest.raises(InvalidPayloadError, match="最后一名管理员"):
        await UserService().admin_update(db_session, user, actor_id=user.id, is_admin=False)
    with pytest.raises(InvalidPayloadError, match="最后一名管理员"):
        await UserService().admin_update(db_session, user, actor_id=user.id, is_active=False)
    with pytest.raises(InvalidPayloadError, match="最后一名管理员"):
        await UserService().soft_delete(db_session, user, actor_id=user.id)


def test_admin_credential_routes_are_read_only_and_force_revoke(
    api_client: TestClient, admin_account: tuple[str, str]
) -> None:
    admin_headers = login(api_client, admin_account)
    target = _create_user(api_client, admin_headers)
    target_account = (target["username"], _PASSWORD)
    user_id = int(target["id"])

    assert (
        api_client.post(
            "/api/v1/admin/dav-credentials",
            json={"user_id": user_id, "label": "not allowed"},
            headers=admin_headers,
        ).status_code
        == 405
    )
    assert (
        api_client.patch(
            "/api/v1/admin/mcp-tokens/1",
            json={"show_original": True},
            headers=admin_headers,
        ).status_code
        == 405
    )

    api_client.post("/api/v1/auth/logout", headers=csrf_headers(api_client))
    owner_headers = login(api_client, target_account)
    issued = api_client.post(
        "/api/v1/me/dav-credentials",
        json={"label": "owner-created", "expires_at": None},
        headers=owner_headers,
    )
    assert issued.status_code == 201, issued.text
    secret = issued.json()["password"]
    credential_id = int(issued.json()["id"])
    assert secret
    assert issued.json()["expires_at"] is None

    api_client.post("/api/v1/auth/logout", headers=csrf_headers(api_client))
    admin_headers = login(api_client, admin_account)
    admin_list = api_client.get(
        "/api/v1/admin/dav-credentials", params={"user_id": user_id}, headers=admin_headers
    )
    assert admin_list.status_code == 200
    assert secret not in json.dumps(admin_list.json())
    assert any(item["id"] == credential_id for item in admin_list.json()["items"])
    assert (
        api_client.delete(
            f"/api/v1/me/dav-credentials/{credential_id}", headers=admin_headers
        ).status_code
        == 404
    )
    revoked = api_client.delete(
        f"/api/v1/admin/dav-credentials/{credential_id}", headers=admin_headers
    )
    assert revoked.status_code == 204

    assert (
        api_client.get(
            "/api/v1/admin/dav-credentials", params={"user_id": user_id}, headers=admin_headers
        ).json()["items"][0]["revoked_at"]
        is not None
    )


async def test_admin_user_actions_write_audit(
    api_client: TestClient,
    admin_account: tuple[str, str],
    integration_settings: Settings,
) -> None:
    headers = login(api_client, admin_account)
    created = _create_user(api_client, headers)
    user_id = int(created["id"])
    target_account = (created["username"], _PASSWORD)
    api_client.post("/api/v1/auth/logout", headers=csrf_headers(api_client))
    owner_headers = login(api_client, target_account)
    issued = api_client.post(
        "/api/v1/me/dav-credentials", json={"label": "Pad"}, headers=owner_headers
    )
    assert issued.status_code == 201, issued.text
    secret = issued.json()["password"]
    cred_id = int(issued.json()["id"])
    api_client.post("/api/v1/auth/logout", headers=csrf_headers(api_client))
    headers = login(api_client, admin_account)
    api_client.delete(f"/api/v1/admin/dav-credentials/{cred_id}", headers=headers)
    api_client.delete(f"/api/v1/admin/users/{user_id}", headers=headers)

    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    try:
        async with session_scope(factory) as session:
            from sqlalchemy import select

            rows = list((await session.scalars(select(AuditLog))).all())
        actions = {row.action for row in rows}
        assert "users.create" in actions
        assert "users.delete" in actions
        assert "dav_credentials.revoke" in actions
        assert all(secret not in json.dumps(row.detail) for row in rows)
    finally:
        await engine.dispose()
