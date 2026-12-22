"""内置 example 插件：设置两通道、REST、MCP、搜索、jobs（需 PostgreSQL）。"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Iterator
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import FrozenClock, reset_clock, set_clock
from meridian.core.config import Settings
from meridian.core.errors import AuthenticationError, InvalidPayloadError, NotFoundError
from meridian.db.models.audit import AuditLog
from meridian.db.models.plugin_api_token import PluginApiToken
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.plugin_api_tokens.service import (
    IssuedPluginApiToken,
    PluginApiTokenService,
    parse_plugin_api_token,
    token_audit_user_agent,
)
from meridian.domain.users.service import UserService
from meridian.main import create_app
from meridian.plugins.context import (
    clear_plugin_enabled_cache,
    clear_plugin_enabled_overrides,
    set_plugin_enabled_override,
)
from meridian.plugins.loader import load_plugins, reset_loaded_plugins
from tests.conftest import TEST_USER_TZID
from tests.integration.conftest import (
    login,
    mcp_call,
    mcp_envelope,
    mcp_headers,
    parse_mcp_http,
)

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


@pytest.fixture(autouse=True)
def _reset_plugin_runtime() -> Iterator[None]:
    reset_loaded_plugins()
    clear_plugin_enabled_cache()
    clear_plugin_enabled_overrides()
    yield
    reset_loaded_plugins()
    clear_plugin_enabled_cache()
    clear_plugin_enabled_overrides()


def test_personal_token_management_routes(
    integration_settings: Settings,
    admin_account: tuple[str, str],
    api_account: tuple[str, str],
) -> None:
    """轮换和使用记录只允许本人通过会话访问，轮换保留原授予的权限。"""
    path = "/api/v1/me/plugin-api-tokens"
    with TestClient(create_app(integration_settings)) as client:
        owner_headers = login(client, api_account)
        permissions = client.get("/api/v1/me/plugin-api-permissions", headers=owner_headers)
        assert permissions.status_code == 200, permissions.text
        assert {
            item["scope"]: item["key"]
            for item in permissions.json()["items"]
            if item["plugin_id"] == "@host"
        } == {
            f"host:{area}.{operation}": f"{area}.{operation}"
            for area in ("calendar", "tasks", "contacts", "time")
            for operation in ("read", "write", "delete")
        }
        response = client.post(
            path,
            headers=owner_headers,
            json={"label": "本人的令牌", "scopes": ["example.status.read", "host:calendar.read"]},
        )
        assert response.status_code == 201, response.text
        original = response.json()
        original_path = f"{path}/{original['id']}"
        assert original["token"].startswith(f"mra_{original['id']}_")
        assert original["last_used_route"] is None

        admin_headers = login(client, admin_account)
        assert client.get(f"{original_path}/usage", headers=admin_headers).status_code == 404
        assert client.post(f"{original_path}/rotate", headers=admin_headers).status_code == 404

        owner_headers = login(client, api_account)
        usage = client.get(f"{original_path}/usage", headers=owner_headers)
        assert usage.status_code == 200, usage.text
        assert usage.json() == {"items": []}
        disabled = client.patch(
            "/api/v1/plugins/example/enabled", headers=owner_headers, json={"enabled": False}
        )
        assert disabled.status_code == 200, disabled.text
        rotated = client.post(f"{original_path}/rotate", headers=owner_headers)
        assert rotated.status_code == 201, rotated.text
        replacement = rotated.json()
        assert replacement["id"] != original["id"]
        assert replacement["token"].startswith(f"mra_{replacement['id']}_")
        for field in ("label", "scopes", "expires_at"):
            assert replacement[field] == original[field]
        assert client.post(f"{original_path}/rotate", headers=owner_headers).status_code == 404

        listed = client.get(path, headers=owner_headers)
        assert listed.status_code == 200, listed.text
        items = {row["id"]: row for row in listed.json()["items"]}
        assert items[original["id"]]["revoked_at"] is not None
        assert items[replacement["id"]]["revoked_at"] is None
        assert all("token" not in row for row in items.values())

        client.cookies.clear()
        bearer = {"Authorization": f"Bearer {replacement['token']}"}
        assert client.get(f"{original_path}/usage", headers=bearer).status_code == 401
        assert client.post(f"{original_path}/rotate", headers=bearer).status_code in {401, 403}


def test_example_admin_user_settings_and_status(
    integration_settings: Settings,
    migrated_database: None,
    admin_account: tuple[str, str],
    api_account: tuple[str, str],
) -> None:
    del migrated_database
    with TestClient(create_app(integration_settings)) as client:
        admin_headers = login(client, admin_account)
        listed = client.get("/api/v1/admin/plugins", headers=admin_headers)
        assert listed.status_code == 200, listed.text
        example = next(item for item in listed.json()["items"] if item["id"] == "example")
        assert example["enabled"] is True
        assert example["origin"] == "in-tree"

        settings_get = client.get("/api/v1/admin/plugins/example/settings", headers=admin_headers)
        assert settings_get.status_code == 200, settings_get.text
        keys = {row["key"] for row in settings_get.json()["items"]}
        assert keys >= {"enabled", "verbose", "label"}

        patched = client.patch(
            "/api/v1/admin/plugins/example/settings",
            json={"items": [{"key": "label", "value": "kitchen"}]},
            headers=admin_headers,
        )
        assert patched.status_code == 200, patched.text
        label = next(row for row in patched.json()["items"] if row["key"] == "label")
        assert label["value"] == "kitchen"

        jobs = client.get("/api/v1/admin/jobs", headers=admin_headers)
        assert jobs.status_code == 200, jobs.text
        names = {item["name"] for item in jobs.json()["descriptors"]}
        assert "plugin.example.tick" in names

        assert (
            client.post(
                "/api/v1/admin/plugin-api-tokens",
                json={
                    "user_id": 1,
                    "label": "admin issue blocked",
                    "scopes": ["example.status.read"],
                },
                headers=admin_headers,
            ).status_code
            == 405
        )
        user_headers = login(client, api_account)
        issued = client.post(
            "/api/v1/me/plugin-api-tokens",
            json={
                "label": "example status test",
                "scopes": ["example.status.read"],
            },
            headers=user_headers,
        )
        assert issued.status_code == 201, issued.text
        plugin_headers = {"Authorization": f"Bearer {issued.json()['token']}"}

        visible = client.get("/api/v1/plugins", headers=user_headers)
        assert visible.status_code == 200, visible.text
        assert any(item["id"] == "example" for item in visible.json()["items"])

        user_patch = client.patch(
            "/api/v1/plugins/example/settings",
            json={"items": [{"key": "show_badge", "value": False}]},
            headers=user_headers,
        )
        assert user_patch.status_code == 200, user_patch.text
        badge = next(row for row in user_patch.json()["items"] if row["key"] == "show_badge")
        assert badge["value"] is False

        status = client.get("/api/v1/plugins/example/status", headers=plugin_headers)
        assert status.status_code == 200, status.text
        assert status.json()["id"] == "example"
        assert status.json()["enabled"] is True

        found = client.get(
            "/api/v1/search",
            params=[("q", "plugin_example_ping"), ("kinds", "plugin_example_ping")],
            headers=user_headers,
        )
        assert found.status_code == 200, found.text
        hits = found.json()["plugin_hits"]
        assert hits[0]["kind"] == "plugin_example_ping"
        assert hits[0]["id"] == "ping"

        disable = client.patch(
            "/api/v1/plugins/example/enabled", json={"enabled": False}, headers=user_headers
        )
        assert disable.status_code == 200, disable.text
        assert (
            client.get("/api/v1/plugins/example/status", headers=plugin_headers).status_code == 404
        )
        permissions = client.get("/api/v1/me/plugin-api-permissions", headers=user_headers)
        assert permissions.status_code == 200, permissions.text
        assert all(item["plugin_id"] != "example" for item in permissions.json()["items"])
        kinds = client.get("/api/v1/search/kinds", headers=user_headers)
        assert kinds.status_code == 200, kinds.text
        assert "plugin_example_ping" not in kinds.json()["plugin_kinds"]
        found = client.get(
            "/api/v1/search",
            params=[("q", "plugin_example_ping"), ("kinds", "plugin_example_ping")],
            headers=user_headers,
        )
        assert found.status_code == 200, found.text
        assert found.json()["plugin_hits"] == []


def test_example_mcp_tool_listed(
    api_client: TestClient,
    mcp_token: str,
    api_account: tuple[str, str],
) -> None:
    response = api_client.post(
        "/mcp",
        headers=mcp_headers(mcp_token, "tools/list"),
        json=mcp_envelope("tools/list"),
    )
    assert response.status_code == 200, response.text
    payload = parse_mcp_http(response)
    tools = payload.get("result", {}).get("tools", [])
    names = {item.get("name") for item in tools}
    assert "plugin_example_ping" in names
    ping = mcp_call(api_client, mcp_token, "plugin_example_ping")
    assert ping.status_code == 200, ping.text

    headers = login(api_client, api_account)
    disabled = api_client.patch(
        "/api/v1/plugins/example/enabled", json={"enabled": False}, headers=headers
    )
    assert disabled.status_code == 200, disabled.text
    response = api_client.post(
        "/mcp",
        headers=mcp_headers(mcp_token, "tools/list"),
        json=mcp_envelope("tools/list"),
    )
    assert response.status_code == 200, response.text
    tools = parse_mcp_http(response)["result"]["tools"]
    assert "plugin_example_ping" not in {item["name"] for item in tools}
    denied = mcp_call(api_client, mcp_token, "plugin_example_ping")
    assert denied.status_code == 200, denied.text
    assert parse_mcp_http(denied)["result"]["isError"] is True


async def test_plugin_api_token_lifecycle_and_user_binding(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    frozen_clock: FrozenClock,
) -> None:
    """验证插件 API Token 的摘要存储、权限校验、用户绑定、过期与吊销。"""
    load_plugins()
    previous_clock = set_clock(frozen_clock)
    try:
        users = UserService()
        owner = await users.create_user(
            db_session,
            username=f"plugin-api-{uuid.uuid4().hex[:12]}",
            password="pw",
            tzid=TEST_USER_TZID,
            runtime=runtime_settings,
        )
        another_user = await users.create_user(
            db_session,
            username=f"plugin-api-{uuid.uuid4().hex[:12]}",
            password="pw",
            tzid=TEST_USER_TZID,
            runtime=runtime_settings,
        )
        service = PluginApiTokenService()
        default = await service.issue_for_user(
            db_session,
            user_id=owner.id,
            label="default expiry",
            scopes=["example.status.read"],
        )
        permanent = await service.issue_for_user(
            db_session,
            user_id=owner.id,
            label="permanent",
            scopes=["example.status.read"],
            expires_at=None,
        )
        assert default.expires_at == default.created_at + timedelta(days=90)
        assert permanent.expires_at is None
        issued = await service.issue_for_user(
            db_session,
            user_id=owner.id,
            label="test client",
            scopes=["example.status.read"],
            expires_at=frozen_clock.now() + timedelta(minutes=1),
        )
        stored = await db_session.get(PluginApiToken, issued.token_id)
        assert stored is not None
        assert issued.token not in stored.token_hash
        verified = await service.verify(db_session, issued.token)
        assert verified is not None
        assert verified.user_id == owner.id
        assert verified.user_id != another_user.id
        assert verified.scopes == frozenset({"example.status.read"})
        assert await service.is_active(db_session, token_id=issued.token_id, user_id=owner.id)
        assert await service.verify(db_session, f"{issued.token}wrong") is None

        with pytest.raises(InvalidPayloadError, match="未登记"):
            await service.issue_for_user(
                db_session,
                user_id=owner.id,
                label="unknown scope",
                scopes=["example.unknown.read"],
            )

        frozen_clock.advance(timedelta(minutes=2))
        assert await service.verify(db_session, issued.token) is None
        assert not await service.is_active(db_session, token_id=issued.token_id, user_id=owner.id)
        with pytest.raises(NotFoundError):
            await service.rotate_for_user(db_session, issued.token_id, user_id=owner.id)

        revoked = await service.issue_for_user(
            db_session,
            user_id=owner.id,
            label="revoked client",
            scopes=["example.status.read"],
        )
        await service.revoke_by_id(db_session, revoked.token_id)
        assert await service.verify(db_session, revoked.token) is None
        assert not await service.is_active(db_session, token_id=revoked.token_id, user_id=owner.id)
    finally:
        set_clock(previous_clock)
        reset_clock()


async def test_personal_token_usage_metadata(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    frozen_clock: FrozenClock,
) -> None:
    """记录、分页及最后使用字段绑定本人令牌，对用户代理作脱敏。"""
    owner = await UserService().create_user(
        db_session,
        username=f"pat-usage-{uuid.uuid4().hex[:12]}",
        password="pw",
        tzid=TEST_USER_TZID,
        runtime=runtime_settings,
    )
    service = PluginApiTokenService(clock=frozen_clock)
    issued = await service.issue_for_user(
        db_session, user_id=owner.id, label="日历读取", scopes=["host:calendar.read"]
    )
    route = "GET /api/v1/events/{event_id}"
    for index in range(21):
        frozen_clock.advance(timedelta(seconds=1))
        await service.record_usage(
            db_session,
            token_id=issued.token_id,
            user_id=owner.id,
            ip="2001:db8::1",
            user_agent=f"client/{index}\x00",
            route=route,
        )
    await service.record_usage(
        db_session,
        token_id=issued.token_id,
        user_id=owner.id,
        ip=None,
        user_agent=f"client {issued.token}",
        route=route,
    )
    usage = await service.list_usage(db_session, issued.token_id, user_id=owner.id)
    assert len(usage) == 20
    assert usage[0].user_agent is None
    assert usage[1].user_agent == "client/20"
    assert usage[1].ip == "2001:db8::1"
    assert usage[-1].user_agent == "client/2"
    assert {item.route for item in usage} == {route}
    with pytest.raises(NotFoundError):
        await service.list_usage(db_session, issued.token_id, user_id=owner.id + 1)

    audit_rows = (
        await db_session.scalars(
            select(AuditLog).where(
                AuditLog.target_type == "plugin_api_token",
                AuditLog.target_id == issued.token_id,
            )
        )
    ).all()
    assert len(audit_rows) == 22
    assert all(row.detail == {"route": route} and row.actor_type == "user" for row in audit_rows)

    stored = await db_session.get(PluginApiToken, issued.token_id)
    assert stored is not None
    assert stored.last_used_at == frozen_clock.now()
    assert stored.last_used_ip is None
    assert stored.last_used_user_agent is None
    assert stored.last_used_route == route
    await service.revoke_by_id(db_session, issued.token_id, user_id=owner.id)
    assert await service.list_usage(db_session, issued.token_id, user_id=owner.id) == usage
    with pytest.raises(AuthenticationError):
        await service.record_usage(
            db_session,
            token_id=issued.token_id,
            user_id=owner.id,
            ip=None,
            user_agent=None,
            route=route,
        )


@pytest.mark.parametrize(
    "user_agent",
    [
        "tool/1 mrd_DUMMY0123_placeholder",
        "tool/1 wdg_DUMMY0123_placeholder",
        "tool/1 MR\x00A_1_example",
        "tool/1 Authorization: Basic placeholder",
        "tool/1 Cookie: session=placeholder",
        "tool/1 meridian_session=placeholder",
        "tool/1 meridian_widget=placeholder",
    ],
)
def test_personal_token_audit_redacts_credentials(user_agent: str) -> None:
    """审计客户端标识时，丢弃误填的不同类型凭据。"""
    assert token_audit_user_agent(user_agent) is None
    assert token_audit_user_agent("x" * 1024) == "x" * 512


async def test_personal_token_rotation_is_atomic(
    integration_settings: Settings, api_account: tuple[str, str]
) -> None:
    """独立事务并发轮换同一令牌时，只产生一个新凭据。"""
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    service = PluginApiTokenService()
    try:
        async with session_scope(factory) as session:
            owner = await UserService().get_by_username_ci(session, api_account[0])
            issued = await service.issue_for_user(
                session,
                user_id=owner.id,
                label="长期客户端",
                scopes=["host:calendar.read"],
                expires_at=None,
            )

        async def rotate() -> IssuedPluginApiToken | None:
            try:
                async with session_scope(factory) as session:
                    return await service.rotate_for_user(
                        session, issued.token_id, user_id=issued.user_id
                    )
            except NotFoundError:
                return None

        results = await asyncio.gather(rotate(), rotate())
        replacements = [result for result in results if result is not None]
        assert len(replacements) == 1
        replacement = replacements[0]
        assert replacement.expires_at is None
        async with session_scope(factory) as session:
            assert await service.verify(session, issued.token) is None
            verified = await service.verify(session, replacement.token)
            assert verified is not None
            assert verified.scopes == frozenset({"host:calendar.read"})
            assert not await service.verify(session, f"mra_{2**63}_unknown-secret")
            assert parse_plugin_api_token(f"mra_{2**63 - 1}_secret") == (2**63 - 1, "secret")
    finally:
        await engine.dispose()


@pytest.mark.parametrize("rotate", [False, True], ids=["revoke", "rotate"])
async def test_personal_token_authentication_waits_for_revocation(
    integration_settings: Settings, api_account: tuple[str, str], rotate: bool
) -> None:
    """认证等待并发撤销提交后返回失败，包含会话已读取旧行的场景。"""
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    service = PluginApiTokenService()
    try:
        async with session_scope(factory) as session:
            owner = await UserService().get_by_username_ci(session, api_account[0])
            issued = await service.issue_for_user(
                session, user_id=owner.id, label="并发认证", scopes=["host:calendar.read"]
            )
        async with factory() as authenticate_session, factory() as revoke_session:
            cached = await authenticate_session.get(PluginApiToken, issued.token_id)
            assert cached is not None and cached.revoked_at is None
            if rotate:
                await service.rotate_for_user(
                    revoke_session, issued.token_id, user_id=issued.user_id
                )
            else:
                await service.revoke_by_id(revoke_session, issued.token_id)
            verification = asyncio.create_task(service.verify(authenticate_session, issued.token))
            try:
                with pytest.raises(TimeoutError):
                    await asyncio.wait_for(asyncio.shield(verification), timeout=0.05)
            finally:
                await revoke_session.commit()
            assert await verification is None
            await authenticate_session.refresh(cached)
            assert cached.last_used_at is None
    finally:
        await engine.dispose()


def test_example_status_404_when_disabled(
    integration_settings: Settings,
    migrated_database: None,
    api_account: tuple[str, str],
) -> None:
    del migrated_database
    with TestClient(create_app(integration_settings)) as client:
        headers = login(client, api_account)
        set_plugin_enabled_override("example", False)
        hidden = client.get("/api/v1/plugins/example/status", headers=headers)
        assert hidden.status_code == 404
