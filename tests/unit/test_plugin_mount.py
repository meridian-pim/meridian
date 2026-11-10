"""插件 REST / jobs 挂载。"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from meridian.api.deps import PluginApiPrincipal, plugin_api_principal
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
from fastapi import APIRouter, Depends

from meridian.api.deps import require_plugin_scope
from meridian.core.job_registry import JobDescriptor
from meridian.plugins.context import PluginContext

PLUGIN_NAME = "Probe"
PLUGIN_VERSION = "0.1.0"

async def tick(ctx) -> None:
    return None

def ping() -> dict[str, bool]:
    return {"ok": True}

def register(ctx: PluginContext) -> None:
    ctx.register_api_permission(
        key="ping.read",
        title="读取 Probe 状态",
        description="允许读取 Probe 插件的 ping 接口。",
    )
    router = APIRouter()
    router.add_api_route(
        "/ping",
        ping,
        methods=["GET"],
        dependencies=[Depends(require_plugin_scope("ping.read"))],
    )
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
        unauthenticated = client.get("/api/v1/plugins/probe/ping")
        assert unauthenticated.status_code == 401, unauthenticated.text
        set_plugin_enabled_override("probe", False)
        hidden = client.get("/api/v1/plugins/probe/ping")
        assert hidden.status_code == 404


def test_plugin_rest_requires_the_registered_scope(settings: Settings, tmp_path: Path) -> None:
    """Token 有效但未授予路由 scope 时拒绝请求。"""
    (tmp_path / "probe").mkdir()
    (tmp_path / "probe" / "__init__.py").write_text(_PLUGIN, encoding="utf-8")
    configured = settings.model_copy(update={"meridian_plugins_dir": tmp_path})
    app = create_app(configured)

    async def active_check() -> bool:
        return True

    without_scope = PluginApiPrincipal(
        user_id=1,
        token_id=1,
        scopes=frozenset(),
        default_tzid="UTC",
        locale_preference="auto",
        _active_check=active_check,
    )
    with_scope = PluginApiPrincipal(
        user_id=1,
        token_id=1,
        scopes=frozenset({"probe.ping.read"}),
        default_tzid="UTC",
        locale_preference="auto",
        _active_check=active_check,
    )
    app.dependency_overrides[plugin_api_principal] = lambda: without_scope

    with TestClient(app) as client:
        denied = client.get("/api/v1/plugins/probe/ping")
        assert denied.status_code == 403, denied.text

        app.dependency_overrides[plugin_api_principal] = lambda: with_scope
        allowed = client.get("/api/v1/plugins/probe/ping")
        assert allowed.status_code == 200, allowed.text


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
