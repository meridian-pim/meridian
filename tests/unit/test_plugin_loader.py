"""插件加载器：一等目录 + 第三方目录。"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from meridian.plugins.context import PluginContext
from meridian.plugins.errors import PluginLoadError
from meridian.plugins.loader import load_plugins, reset_loaded_plugins

pytestmark = pytest.mark.unit

_REGISTER = """\
from meridian.plugins.context import PluginContext

PLUGIN_NAME = "{name}"
PLUGIN_VERSION = "1.2.3"

def register(ctx: PluginContext) -> None:
    ctx.register_live_kind("plugin_{plugin_id}_ping")
"""


@pytest.fixture(autouse=True)
def _reset_plugins() -> Iterator[None]:
    reset_loaded_plugins()
    yield
    reset_loaded_plugins()


def _write_plugin(root: Path, plugin_id: str, *, name: str | None = None) -> Path:
    path = root / plugin_id
    path.mkdir()
    display = name if name is not None else plugin_id
    (path / "__init__.py").write_text(
        _REGISTER.format(name=display, plugin_id=plugin_id),
        encoding="utf-8",
    )
    return path


def test_load_in_tree_and_extra_dir(tmp_path: Path) -> None:
    in_tree = tmp_path / "in_tree"
    extra = tmp_path / "extra"
    in_tree.mkdir()
    extra.mkdir()
    _write_plugin(in_tree, "alpha", name="Alpha")
    _write_plugin(extra, "beta", name="Beta")

    registry = load_plugins(in_tree_root=in_tree, extra_dir=extra)

    assert registry.ids() == ["alpha", "beta"]
    alpha = registry.get("alpha")
    assert alpha is not None
    assert alpha.info.origin == "in-tree"
    assert alpha.info.name == "Alpha"
    assert alpha.info.version == "1.2.3"
    assert alpha.context.live_kinds == ["plugin_alpha_ping"]
    assert alpha.context.is_enabled() is True
    beta = registry.get("beta")
    assert beta is not None
    assert beta.info.origin == "dir"


def test_missing_extra_dir_is_ok(tmp_path: Path) -> None:
    in_tree = tmp_path / "in_tree"
    in_tree.mkdir()
    registry = load_plugins(in_tree_root=in_tree, extra_dir=tmp_path / "missing")
    assert registry.ids() == []


def test_invalid_id_fails(tmp_path: Path) -> None:
    in_tree = tmp_path / "in_tree"
    in_tree.mkdir()
    bad = in_tree / "Not-Valid"
    bad.mkdir()
    (bad / "__init__.py").write_text("def register(ctx):\n    return None\n", encoding="utf-8")
    with pytest.raises(PluginLoadError, match="非法插件 id"):
        load_plugins(in_tree_root=in_tree)


def test_duplicate_id_fails(tmp_path: Path) -> None:
    in_tree = tmp_path / "in_tree"
    extra = tmp_path / "extra"
    in_tree.mkdir()
    extra.mkdir()
    _write_plugin(in_tree, "dup")
    _write_plugin(extra, "dup")
    with pytest.raises(PluginLoadError, match="重复插件 id"):
        load_plugins(in_tree_root=in_tree, extra_dir=extra)


def test_missing_init_fails(tmp_path: Path) -> None:
    in_tree = tmp_path / "in_tree"
    in_tree.mkdir()
    (in_tree / "ghost").mkdir()
    with pytest.raises(PluginLoadError, match=r"缺少 __init__\.py"):
        load_plugins(in_tree_root=in_tree)


def test_missing_register_fails(tmp_path: Path) -> None:
    in_tree = tmp_path / "in_tree"
    in_tree.mkdir()
    plugin = in_tree / "noreg"
    plugin.mkdir()
    (plugin / "__init__.py").write_text("PLUGIN_NAME = 'x'\n", encoding="utf-8")
    with pytest.raises(PluginLoadError, match="没有 callable register"):
        load_plugins(in_tree_root=in_tree)


def test_register_exception_fails(tmp_path: Path) -> None:
    in_tree = tmp_path / "in_tree"
    in_tree.mkdir()
    plugin = in_tree / "boom"
    plugin.mkdir()
    (plugin / "__init__.py").write_text(
        "def register(ctx):\n    raise RuntimeError('nope')\n",
        encoding="utf-8",
    )
    with pytest.raises(PluginLoadError, match="register\\(\\) 失败"):
        load_plugins(in_tree_root=in_tree)


def test_context_collects_registrations() -> None:
    from meridian.plugins.manifest import PluginInfo

    info = PluginInfo(
        id="demo",
        name="Demo",
        version="0.0.1",
        origin="in-tree",
        path=Path(),
    )
    ctx = PluginContext(info)
    ctx.register_live_kind("plugin_demo_x")
    ctx.register_mcp_tool("plugin_demo_ping", lambda: "pong", description="ping")
    assert ctx.live_kinds == ["plugin_demo_x"]
    assert ctx.mcp_tools[0].name == "plugin_demo_ping"


def test_admin_setting_rejects_enabled_key() -> None:
    from meridian.core.settings_registry import SettingDescriptor, SettingType
    from meridian.plugins.manifest import PluginInfo

    info = PluginInfo(
        id="demo",
        name="Demo",
        version="0.0.1",
        origin="in-tree",
        path=Path(),
    )
    ctx = PluginContext(info)
    with pytest.raises(PluginLoadError, match="enabled 是宿主字段"):
        ctx.register_admin_setting(
            SettingDescriptor(
                key="enabled",
                type=SettingType.BOOL,
                default=True,
                description="nope",
            )
        )
