"""内置 example 插件：设置两通道、REST、MCP、搜索、jobs（需 PostgreSQL）。"""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from meridian.core.config import Settings
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.users.service import UserService
from meridian.main import create_app
from meridian.plugins.context import (
    clear_plugin_enabled_cache,
    clear_plugin_enabled_overrides,
    set_plugin_enabled_override,
)
from meridian.plugins.loader import reset_loaded_plugins
from tests.conftest import TEST_USER_TZID
from tests.integration.conftest import login, mcp_call, mcp_envelope, mcp_headers, parse_mcp_http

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

        user_headers = login(client, api_account)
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

        status = client.get("/api/v1/plugins/example/status", headers=user_headers)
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


def test_example_mcp_tool_listed(
    api_client: TestClient,
    mcp_token: str,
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
