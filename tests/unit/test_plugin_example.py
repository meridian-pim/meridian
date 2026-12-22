"""内置 example 插件：默认 in-tree 加载与全部钩子。"""

from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from meridian.core.config import Settings
from meridian.core.job_registry import JOBS
from meridian.core.live import publish, subscribe, unsubscribe
from meridian.core.settings_registry import REGISTRY, SettingType
from meridian.domain.plugin_settings.service import PluginSettingsService
from meridian.domain.search.schemas import PluginSearchHit
from meridian.jobs.handlers import get_handler
from meridian.main import create_app
from meridian.plugins.context import (
    clear_plugin_enabled_cache,
    clear_plugin_enabled_overrides,
    set_plugin_enabled_override,
)
from meridian.plugins.loader import in_tree_plugins_root, load_plugins, reset_loaded_plugins
from meridian.plugins.mount import apply_plugin_jobs
from meridian.plugins.names import mcp_tool_name
from meridian.plugins.search import enabled_live_kinds, enabled_search_kinds, run_plugin_search

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _reset_plugins() -> Iterator[None]:
    reset_loaded_plugins()
    clear_plugin_enabled_cache()
    clear_plugin_enabled_overrides()
    yield
    reset_loaded_plugins()
    clear_plugin_enabled_cache()
    clear_plugin_enabled_overrides()


def test_example_loads_from_default_in_tree_root() -> None:
    registry = load_plugins()
    loaded = registry.get("example")
    assert loaded is not None
    assert loaded.info.id == "example"
    assert loaded.info.origin == "in-tree"
    assert loaded.info.name == "Example"
    assert loaded.info.version == "0.1.0"
    assert loaded.info.path == in_tree_plugins_root() / "example"
    assert loaded.context.is_enabled() is True


def test_example_admin_and_user_settings_channels() -> None:
    loaded = load_plugins().get("example")
    assert loaded is not None
    admin = loaded.context.admin_settings
    admin_keys = [item.key for item in admin]
    assert "enabled" not in admin_keys
    types_by_key = {item.key: item.type for item in admin}
    assert types_by_key.get("verbose") is SettingType.BOOL
    assert types_by_key.get("label") is SettingType.STR
    user = loaded.context.user_settings
    assert user
    assert all(item.key != "enabled" for item in user)

    service = PluginSettingsService()
    listed_admin = service.admin_descriptors("example")
    assert listed_admin[0].key == "enabled"
    assert {item.key for item in listed_admin} >= {"enabled", "verbose", "label"}
    listed_user = service.user_descriptors("example")
    assert {item.key for item in listed_user} == {item.key for item in user}
    assert all(key not in {item.key for item in REGISTRY.descriptors()} for key in admin_keys)
    assert all(
        f"plugin.example.{item.key}" not in {row.key for row in REGISTRY.descriptors()}
        for item in listed_admin
    )


def test_example_job_visible_after_apply_and_create_app(settings: Settings) -> None:
    load_plugins()
    apply_plugin_jobs()
    descriptor = JOBS.get("plugin.example.tick")
    assert descriptor.name == "plugin.example.tick"
    assert descriptor.default_cron is None
    get_handler("plugin.example.tick")

    create_app(settings)
    assert JOBS.get("plugin.example.tick").name == "plugin.example.tick"
    get_handler("plugin.example.tick")


def test_example_rest_status_enabled_and_404_when_disabled(settings: Settings) -> None:
    with TestClient(create_app(settings)) as client:
        unauthenticated = client.get("/api/v1/plugins/example/status")
        assert unauthenticated.status_code == 401, unauthenticated.text
        set_plugin_enabled_override("example", False)
        hidden = client.get("/api/v1/plugins/example/status")
        assert hidden.status_code == 404


async def test_example_mcp_tool_name(settings: Settings) -> None:
    from meridian.mcp.auth import is_write_tool

    app = create_app(settings)
    loaded = app.state.plugins.get("example")
    assert loaded is not None
    registered = {mcp_tool_name("example", item.name) for item in loaded.context.mcp_tools}
    assert "plugin_example_ping" in registered
    tools = await app.state.mcp_server.list_tools()
    assert any(item.name == "plugin_example_ping" for item in tools)
    ping = next(item for item in loaded.context.mcp_tools if item.name == "ping")
    assert ping.write is False
    assert is_write_tool("plugin_example_ping") is False
    assert is_write_tool("event_create") is True


async def test_example_search_kind_fixed_or_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    from meridian.domain.plugin_settings.service import PluginSettingsService

    monkeypatch.setattr(
        PluginSettingsService, "enabled_plugin_ids_for_user", AsyncMock(return_value={"example"})
    )
    load_plugins()
    assert "plugin_example_ping" in enabled_search_kinds()
    miss = SimpleNamespace(
        user_id=7, query="hello", plugin_kinds=frozenset({"plugin_example_ping"})
    )
    assert await run_plugin_search(SimpleNamespace(), miss) == []  # type: ignore[arg-type]
    hit_query = SimpleNamespace(
        user_id=7,
        query="plugin_example_ping",
        plugin_kinds=frozenset({"plugin_example_ping"}),
    )
    hits = await run_plugin_search(SimpleNamespace(), hit_query)  # type: ignore[arg-type]
    assert hits == [
        PluginSearchHit(
            plugin_id="example",
            kind="plugin_example_ping",
            id="ping",
            title="Example ping",
            href="/app/settings/plugins/example",
            snippet="in-tree kitchen-sink",
            score=1.0,
        )
    ]
    set_plugin_enabled_override("example", False)
    assert "plugin_example_ping" not in enabled_search_kinds()


async def test_example_live_kind_publish_accepted() -> None:
    load_plugins()
    assert "plugin_example_ping" in enabled_live_kinds()
    queue = subscribe(7)
    try:
        publish(7, ["plugin_example_ping"])
        assert (await queue.get()).kinds == ("plugin_example_ping",)
    finally:
        unsubscribe(7, queue)


def test_example_status_in_openapi(settings: Settings) -> None:
    spec = create_app(settings).openapi()
    assert "/api/v1/plugins/example/status" in spec["paths"]
    content = spec["paths"]["/api/v1/plugins/example/status"]["get"]["responses"]["200"]["content"]
    schema = content["application/json"]["schema"]
    ref = schema.get("$ref")
    assert isinstance(ref, str)
    name = ref.rsplit("/", 1)[-1]
    props = spec["components"]["schemas"][name]["properties"]
    assert set(props) >= {"id", "version", "enabled"}
