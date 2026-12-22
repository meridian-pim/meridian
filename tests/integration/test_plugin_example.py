"""内置 example 插件：设置两通道、REST、MCP、搜索、jobs（需 PostgreSQL）。"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import FrozenClock, reset_clock, set_clock
from meridian.core.config import Settings
from meridian.core.errors import InvalidPayloadError
from meridian.db.models.plugin_api_token import PluginApiToken
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.plugin_api_tokens.service import PluginApiTokenService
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
