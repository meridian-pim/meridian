"""插件 REST / jobs 挂载。"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from mcp.server import MCPServer

from meridian.api.deps import PluginApiPrincipal, get_session, plugin_api_principal
from meridian.core.config import Settings
from meridian.core.job_registry import JOBS
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.jobs.schedule import job_enabled, next_run_at
from meridian.domain.plugin_api_tokens.service import PluginApiTokenService
from meridian.main import create_app
from meridian.mcp.auth import is_write_tool
from meridian.mcp.context import get_host_app
from meridian.plugins.context import (
    clear_plugin_enabled_cache,
    clear_plugin_enabled_overrides,
    set_plugin_enabled_override,
)
from meridian.plugins.loader import get_loaded_plugins, reset_loaded_plugins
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


def test_plugin_rest_requires_the_registered_scope(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Token 有效但未授予路由 scope 时拒绝请求。"""
    (tmp_path / "probe").mkdir()
    (tmp_path / "probe" / "__init__.py").write_text(_PLUGIN, encoding="utf-8")
    configured = settings.model_copy(update={"meridian_plugins_dir": tmp_path})
    app = create_app(configured)
    app.dependency_overrides[get_session] = lambda: None
    record_usage = AsyncMock()
    monkeypatch.setattr(PluginApiTokenService, "record_usage", record_usage)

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
        record_usage.assert_not_awaited()

        app.dependency_overrides[plugin_api_principal] = lambda: with_scope
        allowed = client.get("/api/v1/plugins/probe/ping")
        assert allowed.status_code == 200, allowed.text
        assert record_usage.await_args is not None
        assert record_usage.await_args.kwargs["route"] == "GET /api/v1/plugins/probe/ping"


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


def test_safe_mode_does_not_execute_external_plugin(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    plugin = tmp_path / "safe_probe"
    plugin.mkdir()
    marker = tmp_path / "imported"
    (plugin / "__init__.py").write_text(
        f"from pathlib import Path\nPath({str(marker)!r}).touch()\n", encoding="utf-8"
    )
    monkeypatch.setenv("MERIDIAN_PLUGINS_SAFE_MODE", "true")
    configured = Settings.model_validate(
        {
            **settings.model_dump(exclude={"meridian_plugins_safe_mode"}),
            "meridian_plugins_dir": tmp_path,
        }
    )

    with TestClient(create_app(configured)) as client:
        assert client.get("/health").status_code == 200

    assert get_loaded_plugins().ids() == ["example"]
    assert not marker.exists()


def test_failed_http_mount_preserves_previous_registry_and_jobs(
    settings: Settings, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    prior = create_app(settings).state.plugins
    previous_jobs = JOBS.names()
    prior_module = sys.modules.get("meridian_ext_plugin_probe")
    plugin = tmp_path / "probe"
    plugin.mkdir()
    broken = _PLUGIN.replace('dependencies=[Depends(require_plugin_scope("ping.read"))],', "")
    (plugin / "__init__.py").write_text(
        broken.replace('"/ping"', '"/private-token"'), encoding="utf-8"
    )
    configured = settings.model_copy(
        update={"meridian_plugins_dir": tmp_path, "meridian_plugins_failure_mode": "skip"}
    )

    with pytest.raises(SystemExit, match="HTTP 路由装配失败") as raised:
        create_app(configured)

    assert raised.value.__suppress_context__
    assert "private-token" not in str(raised.value)
    assert "plugins_failed" in caplog.text
    assert "private-token" not in caplog.text
    assert get_loaded_plugins() is prior
    assert JOBS.names() == previous_jobs
    assert sys.modules.get("meridian_ext_plugin_probe") is prior_module


def test_duplicate_job_keeps_other_jobs_unregistered(settings: Settings, tmp_path: Path) -> None:
    create_app(settings)
    previous_jobs = JOBS.names()
    plugin = tmp_path / "job_probe"
    plugin.mkdir()
    duplicate = _PLUGIN.replace(
        '    ctx.register_mcp_tool("ping", ping, description="ping")',
        "    ctx.register_job(ctx.jobs[0].descriptor, tick)",
    ).replace("plugin.probe.tick", "plugin.job_probe.tick")
    (plugin / "__init__.py").write_text(duplicate, encoding="utf-8")
    configured = settings.model_copy(update={"meridian_plugins_dir": tmp_path})

    with pytest.raises(SystemExit, match="插件任务登记失败"):
        create_app(configured)

    assert JOBS.names() == previous_jobs
    assert "meridian_ext_plugin_job_probe" not in sys.modules


def test_duplicate_mcp_names_do_not_publish_plugin_tools(
    settings: Settings, tmp_path: Path
) -> None:
    for plugin_id, local_name in (("first", "second_query"), ("first_second", "query")):
        plugin = tmp_path / plugin_id
        plugin.mkdir()
        (plugin / "__init__.py").write_text(
            f"""\
def query() -> str:
    return "result"

def register(ctx):
    ctx.register_mcp_tool({local_name!r}, query, description="Query")
""",
            encoding="utf-8",
        )
    configured = settings.model_copy(update={"meridian_plugins_dir": tmp_path})

    with pytest.raises(SystemExit, match="MCP 工具装配失败"):
        create_app(configured)

    assert get_loaded_plugins().ids() == []
    assert not is_write_tool("plugin_first_second_query")


def test_failed_mcp_transport_keeps_previous_write_tools(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    plugin = tmp_path / "probe"
    plugin.mkdir()
    (plugin / "__init__.py").write_text(_PLUGIN, encoding="utf-8")
    configured = settings.model_copy(update={"meridian_plugins_dir": tmp_path})
    prior_app = create_app(configured)
    assert is_write_tool("plugin_probe_ping")

    def fail(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("transport failed")

    monkeypatch.setattr(MCPServer, "streamable_http_app", fail)
    with pytest.raises(RuntimeError, match="transport failed"):
        create_app(settings)

    assert is_write_tool("plugin_probe_ping")
    assert get_host_app() is prior_app
    assert get_loaded_plugins() is prior_app.state.plugins
