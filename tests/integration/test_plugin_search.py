"""插件搜索 REST：测试回调 kind、禁用插件、kinds 元数据。"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from meridian.core.config import Settings
from meridian.main import create_app
from meridian.plugins.context import (
    clear_plugin_enabled_cache,
    clear_plugin_enabled_overrides,
    set_plugin_enabled_override,
)
from meridian.plugins.loader import reset_loaded_plugins
from tests.integration.conftest import login

pytestmark = pytest.mark.integration

_PLUGIN = """\
from meridian.plugins.context import PluginContext

PLUGIN_NAME = "Probe"
PLUGIN_VERSION = "0.1.0"

def query_ping(parsed, session):
    del session
    text = parsed.query or ""
    if text and "miss" in text:
        return []
    return [{"id": "hit-1", "title": "Ping", "href": "/app/settings"}]

def register(ctx: PluginContext) -> None:
    ctx.register_search_kind("plugin_probe_ping", query_ping)
    ctx.register_live_kind("plugin_probe_tick")
"""


@pytest.fixture(autouse=True)
def _reset_plugin_runtime() -> Iterator[None]:
    reset_loaded_plugins()
    clear_plugin_enabled_cache()
    clear_plugin_enabled_overrides()
    yield
    reset_loaded_plugins()
    clear_plugin_enabled_cache()
    clear_plugin_enabled_overrides()


def _plugin_client(settings: Settings, root: Path) -> TestClient:
    (root / "probe").mkdir()
    (root / "probe" / "__init__.py").write_text(_PLUGIN, encoding="utf-8")
    configured = settings.model_copy(update={"meridian_plugins_dir": root})
    return TestClient(create_app(configured))


def test_search_plugin_kind_and_metadata(
    integration_settings: Settings,
    migrated_database: None,
    api_account: tuple[str, str],
    tmp_path: Path,
) -> None:
    del migrated_database
    with _plugin_client(integration_settings, tmp_path) as client:
        headers = login(client, api_account)
        kinds = client.get("/api/v1/search/kinds", headers=headers)
        assert kinds.status_code == 200, kinds.text
        body = kinds.json()
        assert "event" in body["kinds"]
        assert "plugin_probe_ping" in body["plugin_kinds"]
        assert "plugin_probe_ping" in body["kinds"]

        found = client.get(
            "/api/v1/search",
            params=[("q", "hello"), ("kinds", "plugin_probe_ping")],
            headers=headers,
        )
        assert found.status_code == 200, found.text
        payload = found.json()
        assert payload["events"] == []
        assert payload["tasks"] == []
        assert payload["contacts"] == []
        assert payload["time_records"] == []
        assert payload["items"] == []
        assert payload["plugin_hits"] == [
            {
                "plugin_id": "probe",
                "kind": "plugin_probe_ping",
                "id": "hit-1",
                "title": "Ping",
                "href": "/app/settings",
                "snippet": None,
                "score": 0.0,
            }
        ]

        set_plugin_enabled_override("probe", False)
        hidden_kinds = client.get("/api/v1/search/kinds", headers=headers)
        assert hidden_kinds.status_code == 200
        assert "plugin_probe_ping" not in hidden_kinds.json()["plugin_kinds"]
        rejected = client.get(
            "/api/v1/search",
            params=[("q", "hello"), ("kinds", "plugin_probe_ping")],
            headers=headers,
        )
        assert rejected.status_code == 400
        skipped = client.get("/api/v1/search", params={"q": "hello"}, headers=headers)
        assert skipped.status_code == 200, skipped.text
        assert skipped.json()["plugin_hits"] == []
