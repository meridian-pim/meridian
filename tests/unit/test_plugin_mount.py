"""插件 REST / jobs 挂载。"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from meridian.core.config import Settings
from meridian.core.job_registry import JOBS
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.jobs.schedule import job_enabled, next_run_at
from meridian.main import create_app
from meridian.plugins.context import (
    clear_plugin_enabled_cache,
    clear_plugin_enabled_overrides,
    set_plugin_enabled_override,
)
from meridian.plugins.loader import reset_loaded_plugins
from meridian.plugins.names import mcp_tool_name, plugin_id_from_job_name

pytestmark = pytest.mark.unit

_PLUGIN = """\
from fastapi import APIRouter

from meridian.core.job_registry import JobDescriptor
from meridian.plugins.context import PluginContext

PLUGIN_NAME = "Probe"
PLUGIN_VERSION = "0.1.0"

async def tick(ctx) -> None:
    return None

def ping() -> dict[str, bool]:
    return {"ok": True}

def register(ctx: PluginContext) -> None:
    router = APIRouter()
    router.add_api_route("/ping", ping, methods=["GET"])
    ctx.register_router(router)
    ctx.register_job(
        JobDescriptor(
            name="plugin.probe.tick",
            title="Probe tick",
            description="demo",
            default_cron="0 4 * * *",
        ),
        tick,
    )
    ctx.register_mcp_tool("ping", ping, description="ping")
"""


@pytest.fixture(autouse=True)
def _reset() -> Iterator[None]:
    reset_loaded_plugins()
    clear_plugin_enabled_cache()
    clear_plugin_enabled_overrides()
    yield
    reset_loaded_plugins()
    clear_plugin_enabled_cache()
    clear_plugin_enabled_overrides()


def test_plugin_id_from_job_name() -> None:
    assert plugin_id_from_job_name("plugin.probe.tick") == "probe"
    assert plugin_id_from_job_name("cleanup") is None
    assert mcp_tool_name("probe", "ping") == "plugin_probe_ping"
    assert mcp_tool_name("probe", "plugin_probe_ping") == "plugin_probe_ping"


def test_plugin_rest_404_when_disabled(settings: Settings, tmp_path: Path) -> None:
    (tmp_path / "probe").mkdir()
    (tmp_path / "probe" / "__init__.py").write_text(_PLUGIN, encoding="utf-8")
    configured = settings.model_copy(update={"meridian_plugins_dir": tmp_path})
    with TestClient(create_app(configured)) as client:
        ok = client.get("/api/v1/plugins/probe/ping")
        assert ok.status_code == 200, ok.text
        assert ok.json() == {"ok": True}
        set_plugin_enabled_override("probe", False)
        hidden = client.get("/api/v1/plugins/probe/ping")
        assert hidden.status_code == 404


def test_plugin_job_schedule_uses_default_cron_and_enabled_flag(
    settings: Settings, tmp_path: Path
) -> None:
    (tmp_path / "probe").mkdir()
    (tmp_path / "probe" / "__init__.py").write_text(_PLUGIN, encoding="utf-8")
    configured = settings.model_copy(update={"meridian_plugins_dir": tmp_path})
    create_app(configured)
    descriptor = JOBS.get("plugin.probe.tick")
    runtime = RuntimeSettings.defaults()
    nxt = next_run_at(descriptor, runtime)
    assert nxt is not None
    assert nxt.hour == 4
    assert nxt.minute == 0
    assert job_enabled(descriptor, runtime) is True
    set_plugin_enabled_override("probe", False)
    assert next_run_at(descriptor, runtime) is None
    assert job_enabled(descriptor, runtime) is False
