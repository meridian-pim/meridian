"""REST 登录 / 注销 / 当前用户。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from meridian.core.config import Settings
from meridian.db.models.audit import AuditLog
from meridian.db.session import create_engine, create_session_factory, session_scope
from tests.integration.conftest import csrf_headers, login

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


def test_csrf_cookie_refresh_rejects_unexpected_values(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    username, password = api_account
    api_client.cookies.set("meridian_csrf", "invalid-value", domain="testserver.local", path="/")
    signed_in = api_client.post(
        "/api/v1/auth/login", json={"username": username, "password": password}
    )
    assert signed_in.status_code == 200
    token = signed_in.json()["csrf_token"]
    assert token == api_client.cookies.get("meridian_csrf")
    assert token != "invalid-value"

    refreshed = api_client.get("/api/v1/auth/me")
    assert refreshed.json()["csrf_token"] == token
    api_client.cookies.set("meridian_csrf", "invalid-value", domain="testserver.local", path="/")
    refreshed = api_client.get("/api/v1/auth/me")
    assert refreshed.status_code == 200
    replacement = refreshed.json()["csrf_token"]
    assert replacement != "invalid-value"
    assert replacement == api_client.cookies.get("meridian_csrf")
    assert "invalid-value" not in refreshed.headers.get("set-cookie", "")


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
    assert response.json()["error"]["detail"] == {"reason": "csrf_mismatch"}


def test_user_manages_access_credentials_with_type_specific_defaults(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    now = datetime.now(UTC)

    dav = api_client.post(
        "/api/v1/me/dav-credentials",
        json={"label": "DAV default"},
        headers=headers,
    )
    assert dav.status_code == 201, dav.text
    assert dav.json()["expires_at"] is None
    assert dav.json()["password"]

    custom_expiry = now + timedelta(days=14)
    mcp = api_client.post(
        "/api/v1/me/mcp-tokens",
        json={"label": "MCP custom", "expires_at": custom_expiry.isoformat()},
        headers=headers,
    )
    assert mcp.status_code == 201, mcp.text
    assert (
        abs((datetime.fromisoformat(mcp.json()["expires_at"]) - custom_expiry).total_seconds()) < 2
    )
    assert mcp.json()["token"].startswith(mcp.json()["prefix"] + "_")

    widget = api_client.post(
        "/api/v1/me/widget-tokens",
        json={"label": "Widget default", "allowed_cidrs": "10.0.0.0/8"},
        headers=headers,
    )
    assert widget.status_code == 201, widget.text
    widget_expiry = datetime.fromisoformat(widget.json()["expires_at"])
    assert now + timedelta(days=89) < widget_expiry <= now + timedelta(days=90, minutes=1)

    mcp_list = api_client.get("/api/v1/me/mcp-tokens", headers=headers)
    widget_list = api_client.get("/api/v1/me/widget-tokens", headers=headers)
    dav_list = api_client.get("/api/v1/me/dav-credentials", headers=headers)
    assert mcp_list.status_code == widget_list.status_code == dav_list.status_code == 200
    assert mcp.json()["token"] not in str(mcp_list.json())
    assert widget.json()["token"] not in str(widget_list.json())
    assert dav.json()["password"] not in str(dav_list.json())

    revoked = api_client.delete(f"/api/v1/me/mcp-tokens/{mcp.json()['id']}", headers=headers)
    assert revoked.status_code == 204
    assert any(
        item["id"] == mcp.json()["id"] and item["revoked_at"] is not None
        for item in api_client.get("/api/v1/me/mcp-tokens", headers=headers).json()["items"]
    )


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


@pytest.mark.parametrize(
    "path", ["dav-credentials", "mcp-tokens", "widget-tokens", "plugin-api-tokens"]
)
def test_rotate_personal_key(
    api_client: TestClient,
    api_account: tuple[str, str],
    other_api_account: tuple[str, str],
    monkeypatch: pytest.MonkeyPatch,
    path: str,
) -> None:
    """走实际鉴权，缓存和旧小组件 Cookie 在同记录换密后也必须失效。"""
    from concurrent.futures import ThreadPoolExecutor

    from tests.integration.conftest import mcp_envelope, mcp_headers

    c = api_client
    api = "/api/v1/me/" + path
    h = login(c, api_account)
    options: dict[str, object] = {
        "label": "合成测试",
        "expires_at": (datetime.now(UTC) + timedelta(minutes=8)).isoformat(),
    }
    if path.startswith(("dav", "mcp")):
        options["show_original"] = True
    if path.startswith("plugin"):
        options["scopes"] = ["host:tasks.read"]
    issued = c.post(api, json=options, headers=h)
    assert issued.status_code == 201
    old = issued.json()
    assert old["public_id"] == str(old["id"]).zfill(4)
    item = api + "/" + old["public_id"]
    key = "password" if path.startswith("dav") else "token"

    def check(secret: str, valid: bool) -> None:
        bearer = {"Authorization": "Bearer " + secret}
        if path.startswith("dav"):
            res = c.request(
                "PROPFIND", "/dav/", headers={"Depth": "0"}, auth=(api_account[0], secret)
            )
        elif path.startswith("mcp"):
            res = c.post(
                "/mcp", headers=mcp_headers(secret, "tools/list"), json=mcp_envelope("tools/list")
            )
        elif path.startswith("widget"):
            res = c.get("/api/v1/widget/today", headers=bearer)
        else:
            res = c.get("/api/v1/tasks", headers=bearer)
        assert res.status_code in ((200, 207) if valid else (401, 403))

    c.cookies = {}
    check(old[key], True)
    if path.startswith("widget"):
        assert c.post("/api/v1/widget/session", json={"token": old[key]}).status_code == 204
        assert c.get("/api/v1/widget/today").status_code == 200
    cookies = c.cookies
    assert c.post(
        item + "/rotate", headers={"Authorization": "Bearer " + old[key]}
    ).status_code in (401, 403)
    c.cookies = {}
    assert c.post(item + "/rotate", headers=login(c, other_api_account)).status_code == 404
    owner = login(c, api_account)
    assert c.post(item + "/rotate").status_code == 403
    first = {**owner, "If-Match": '"1"'}
    from meridian.api.v1 import auth
    from meridian.core.errors import ConflictError

    async def rollback(*args: object, **kwargs: object) -> None:
        raise ConflictError("合成审计失败")

    with monkeypatch.context() as local:
        local.setattr(auth, "_audit_rotation", rollback)
        assert c.post(item + "/rotate", headers=first).status_code == 409
    web = c.cookies
    c.cookies = {}
    check(old[key], True)
    c.cookies = web
    with ThreadPoolExecutor(2) as pool:
        results = [pool.submit(c.post, item + "/rotate", headers=first) for _ in range(2)]
        responses = [job.result(timeout=15) for job in results]
    assert sorted(r.status_code for r in responses) == [201, 404]
    rotated = next(r for r in responses if r.status_code == 201)
    assert "no-store" in rotated.headers["cache-control"]
    new = rotated.json()
    assert new["key_version"] == 2
    for field in [
        "label",
        "created_at",
        "id",
        "public_id",
        "expires_at",
        "scopes",
        "allowed_cidrs",
        "show_original",
    ]:
        assert old.get(field) == new.get(field)
    assert c.delete(item, headers=first).status_code == 404
    assert c.delete(item, headers=owner).status_code == 404
    web = c.cookies
    c.cookies = cookies
    if path.startswith("widget"):
        assert c.get("/api/v1/widget/today").status_code == 401
    c.cookies = {}
    check(old[key], False)
    check(new[key], True)
    c.cookies = web
    second = {**owner, "If-Match": '"2"'}
    with ThreadPoolExecutor(2) as pool:
        revoke = pool.submit(c.delete, item, headers=second)
        replace = pool.submit(c.post, item + "/rotate", headers=second)
        deleted = revoke.result(timeout=15).status_code
        changed = replace.result(timeout=15)
    assert (deleted, changed.status_code) in ((204, 404), (404, 201))
    if changed.status_code == 201:
        assert c.delete(item, headers={**owner, "If-Match": '"3"'}).status_code == 204
    assert c.post(item + "/rotate", headers=second).status_code == 404
    c.cookies = {}
    check(new[key], False)
