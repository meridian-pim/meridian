"""插件宿主 SDK：slug 与只读门面，不连库。"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from meridian.core.errors import ReadOnlyCollectionError
from meridian.core.ids import is_valid_slug
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.plugins.context import PluginContext
from meridian.plugins.manifest import PluginInfo
from meridian.plugins.sdk import PluginCollections, PluginHost, plugin_collection_slug

pytestmark = pytest.mark.unit


def test_plugin_collection_slug_hyphenates_underscore() -> None:
    slug = plugin_collection_slug("my_plugin", "Hello World")
    assert slug == "plugin-my-plugin-hello-world"
    assert is_valid_slug(slug)


def test_plugin_collection_slug_truncates() -> None:
    slug = plugin_collection_slug("demo", "x" * 80)
    assert len(slug) <= 64
    assert slug.startswith("plugin-demo-")
    assert is_valid_slug(slug)


def test_require_writable_rejects_generated() -> None:
    cols = PluginCollections("demo", RuntimeSettings.defaults())
    with pytest.raises(ReadOnlyCollectionError):
        cols.require_writable(SimpleNamespace(id=1, source_type="generated"))  # type: ignore[arg-type]
    cols.require_writable(SimpleNamespace(id=2, source_type="local"))  # type: ignore[arg-type]


def test_context_host_is_per_call(runtime_settings: RuntimeSettings) -> None:
    ctx = PluginContext(
        PluginInfo(id="demo", name="Demo", version="0", origin="in-tree", path=Path())
    )
    first = ctx.host(runtime_settings)
    second = ctx.host(runtime_settings)
    assert isinstance(first, PluginHost)
    assert first is not second
    assert first.plugin_id == "demo"
