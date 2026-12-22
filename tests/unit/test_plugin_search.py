"""插件搜索 kind：前缀校验、启用旗标、查询回调。"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from meridian.core.errors import InvalidPayloadError
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.plugin_settings.service import PluginSettingsService
from meridian.domain.search.schemas import (
    KIND_EVENT,
    SEARCH_KINDS,
    PluginSearchHit,
    partition_search_kinds,
)
from meridian.domain.search.service import SearchService
from meridian.plugins.context import (
    PluginContext,
    clear_plugin_enabled_overrides,
    set_plugin_enabled_override,
)
from meridian.plugins.errors import PluginLoadError
from meridian.plugins.loader import load_plugins, reset_loaded_plugins
from meridian.plugins.manifest import PluginInfo
from meridian.plugins.search import enabled_search_kinds, run_plugin_search

pytestmark = pytest.mark.unit

_PLUGIN = """\
from meridian.plugins.context import PluginContext

PLUGIN_NAME = "Probe"
PLUGIN_VERSION = "0.1.0"

def query_ping(parsed, session):
    del session
    text = parsed.query or ""
    if "miss" in text:
        return []
    return [{"id": "hit-1", "title": "Ping", "href": "/app/settings", "score": 1.25}]

def register(ctx: PluginContext) -> None:
    ctx.register_search_kind("plugin_probe_ping", query_ping)
    ctx.register_live_kind("plugin_probe_tick")
"""


@pytest.fixture(autouse=True)
def _reset() -> Iterator[None]:
    reset_loaded_plugins()
    clear_plugin_enabled_overrides()
    yield
    reset_loaded_plugins()
    clear_plugin_enabled_overrides()


@pytest.fixture(autouse=True)
def _enabled_user_plugins(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        PluginSettingsService, "enabled_plugin_ids_for_user", AsyncMock(return_value={"probe"})
    )


def _write_probe(root: Path) -> None:
    path = root / "probe"
    path.mkdir()
    (path / "__init__.py").write_text(_PLUGIN, encoding="utf-8")


def test_partition_keeps_first_party_closed() -> None:
    plugin = frozenset({"plugin_probe_ping"})
    first, extra = partition_search_kinds(None, plugin)
    assert first == SEARCH_KINDS
    assert extra == plugin
    first, extra = partition_search_kinds({KIND_EVENT}, plugin)
    assert first == frozenset({KIND_EVENT})
    assert extra == frozenset()
    first, extra = partition_search_kinds({"plugin_probe_ping"}, plugin)
    assert first == frozenset()
    assert extra == plugin
    with pytest.raises(InvalidPayloadError, match="kinds"):
        partition_search_kinds({"note"}, plugin)
    with pytest.raises(InvalidPayloadError, match="kinds"):
        partition_search_kinds({"plugin_other_x"}, plugin)


def test_register_rejects_unprefixed_kind() -> None:
    ctx = PluginContext(
        PluginInfo(id="probe", name="Probe", version="0", origin="in-tree", path=Path())
    )
    with pytest.raises(PluginLoadError, match="plugin_probe_"):
        ctx.register_search_kind("event", lambda *_args: [])
    with pytest.raises(PluginLoadError, match="plugin_probe_"):
        ctx.register_live_kind("events")


def test_load_invalid_search_kind_fails(tmp_path: Path) -> None:
    plugin = tmp_path / "probe"
    plugin.mkdir()
    (plugin / "__init__.py").write_text(
        "def register(ctx):\n    ctx.register_search_kind('event', lambda *_: [])\n",
        encoding="utf-8",
    )
    with pytest.raises(PluginLoadError, match="plugin_probe_"):
        load_plugins(in_tree_root=tmp_path)


def test_enabled_search_kinds_and_callback(tmp_path: Path) -> None:
    _write_probe(tmp_path)
    load_plugins(in_tree_root=tmp_path)
    assert enabled_search_kinds() == frozenset({"plugin_probe_ping"})
    set_plugin_enabled_override("probe", False)
    assert enabled_search_kinds() == frozenset()


async def test_run_plugin_search_returns_dto(tmp_path: Path) -> None:
    _write_probe(tmp_path)
    load_plugins(in_tree_root=tmp_path)
    parsed = SimpleNamespace(
        user_id=1, query="hello", plugin_kinds=frozenset({"plugin_probe_ping"})
    )
    hits = await run_plugin_search(SimpleNamespace(), parsed)  # type: ignore[arg-type]
    assert hits == [
        PluginSearchHit(
            plugin_id="probe",
            kind="plugin_probe_ping",
            id="hit-1",
            title="Ping",
            href="/app/settings",
            snippet=None,
            score=1.25,
        )
    ]
    parsed_miss = SimpleNamespace(
        user_id=1, query="miss", plugin_kinds=frozenset({"plugin_probe_ping"})
    )
    assert await run_plugin_search(SimpleNamespace(), parsed_miss) == []  # type: ignore[arg-type]


async def test_search_service_plugin_kind_skips_first_party(
    tmp_path: Path,
    runtime_settings: RuntimeSettings,
) -> None:
    _write_probe(tmp_path)
    load_plugins(in_tree_root=tmp_path)
    result = await SearchService(runtime_settings).search(
        SimpleNamespace(),  # type: ignore[arg-type]
        1,
        query="hello",
        kinds={"plugin_probe_ping"},
        start=None,
        end=None,
        calendars=None,
        addressbooks=None,
        tags_any=None,
        tags_all=None,
        tags_not=None,
        status=None,
        priority=None,
        source=None,
        limit=20,
        cursor=None,
    )
    assert result.events == []
    assert result.tasks == []
    assert result.contacts == []
    assert result.time_records == []
    assert result.items == []
    assert len(result.plugin_hits) == 1
    assert result.plugin_hits[0].title == "Ping"
    assert result.plugin_hits[0].kind == "plugin_probe_ping"

    paged = await SearchService(runtime_settings).search(
        SimpleNamespace(),  # type: ignore[arg-type]
        1,
        query="hello",
        kinds={"plugin_probe_ping"},
        start=None,
        end=None,
        calendars=None,
        addressbooks=None,
        tags_any=None,
        tags_all=None,
        tags_not=None,
        status=None,
        priority=None,
        source=None,
        limit=20,
        cursor={"score": 1.0, "resource_id": 1, "kind": "event"},
    )
    assert paged.plugin_hits == []


async def test_disabled_plugin_kind_is_unknown(
    tmp_path: Path, runtime_settings: RuntimeSettings
) -> None:
    _write_probe(tmp_path)
    load_plugins(in_tree_root=tmp_path)
    set_plugin_enabled_override("probe", False)
    with pytest.raises(InvalidPayloadError, match="kinds"):
        SearchService(runtime_settings).prepare(
            1,
            query="hello",
            kinds={"plugin_probe_ping"},
            start=None,
            end=None,
            calendars=None,
            addressbooks=None,
            tags_any=None,
            tags_all=None,
            tags_not=None,
            status=None,
            priority=None,
            source=None,
            limit=20,
            cursor=None,
        )


def test_in_app_href_rejects_protocol_relative() -> None:
    from meridian.plugins.search import in_app_href

    assert in_app_href("/app/settings") == "/app/settings"
    assert in_app_href("//evil.example/phish") is None
    assert in_app_href("https://evil.example/") is None
    assert in_app_href(None) is None
