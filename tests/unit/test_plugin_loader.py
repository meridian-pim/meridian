"""插件加载器：一等目录 + 第三方目录。"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from meridian.plugins.context import PluginContext
from meridian.plugins.errors import PluginLoadError
from meridian.plugins.loader import (
    get_loaded_plugins,
    load_plugins,
    plugins_are_loaded,
    reset_loaded_plugins,
)

pytestmark = pytest.mark.unit

_REGISTER = """\
from meridian.plugins.context import PluginContext

PLUGIN_NAME = "{name}"
PLUGIN_VERSION = "1.2.3"

def register(ctx: PluginContext) -> None:
    ctx.register_live_kind("plugin_{plugin_id}_ping")
"""

_DYNAMIC_SETTINGS_PLUGIN = """\
from meridian.core.settings_registry import SettingDescriptor, SettingType
from meridian.domain.reminders.registry import registered_reminder_types
from meridian.plugins.context import PluginContext

PLUGIN_NAME = "Dynamic settings"
PLUGIN_VERSION = "1.0.0"
FACTORY_CALLS = []

def _settings():
    FACTORY_CALLS.append("called")
    return tuple(
        SettingDescriptor(
            key=f"priority_{reminder_type.id}",
            type=SettingType.INT,
            default=5,
            minimum=0,
            maximum=10,
            description=reminder_type.name,
        )
        for reminder_type in registered_reminder_types().values()
    )

def register(ctx: PluginContext) -> None:
    ctx.register_user_settings_factory(_settings)
"""

_CUSTOM_REMINDER_PLUGIN = """\
from meridian.plugins.context import PluginContext

PLUGIN_NAME = "Custom reminder"
PLUGIN_VERSION = "1.0.0"

def register(ctx: PluginContext) -> None:
    ctx.register_reminder_type(
        "custom",
        title="自定义提醒",
        description="测试加载后设置",
        variables=(),
        title_template="自定义标题",
        body_template="自定义正文",
    )
"""


@pytest.fixture(autouse=True)
def _reset_plugins() -> Iterator[None]:
    reset_loaded_plugins()
    yield
    reset_loaded_plugins()


def _write_plugin(
    root: Path,
    plugin_id: str,
    *,
    name: str | None = None,
    code: str | None = None,
) -> Path:
    path = root / plugin_id
    path.mkdir()
    display = name if name is not None else plugin_id
    (path / "__init__.py").write_text(
        code if code is not None else _REGISTER.format(name=display, plugin_id=plugin_id),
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


def test_user_settings_factory_runs_after_all_plugins_register(tmp_path: Path) -> None:
    _write_plugin(tmp_path, "aaa_settings", code=_DYNAMIC_SETTINGS_PLUGIN)
    _write_plugin(tmp_path, "zzz_reminder", code=_CUSTOM_REMINDER_PLUGIN)

    registry = load_plugins(in_tree_root=tmp_path)

    settings_plugin = registry.get("aaa_settings")
    assert settings_plugin is not None
    keys = {item.key for item in settings_plugin.context.user_settings}
    assert "priority_work_soon" in keys
    assert "priority_plugin_zzz_reminder_custom" in keys
    assert settings_plugin.module.FACTORY_CALLS == ["called"]


def test_user_settings_factory_rejects_duplicate_keys(tmp_path: Path) -> None:
    code = """\
from meridian.core.settings_registry import SettingDescriptor, SettingType
from meridian.plugins.context import PluginContext

PLUGIN_NAME = "Duplicate settings"
PLUGIN_VERSION = "1.0.0"

def _settings():
    return [SettingDescriptor(
        key="answer",
        type=SettingType.INT,
        default=5,
        description="duplicate",
    )]

def register(ctx: PluginContext) -> None:
    ctx.register_user_setting(SettingDescriptor(
        key="answer",
        type=SettingType.INT,
        default=5,
        description="static",
    ))
    ctx.register_user_settings_factory(_settings)
"""
    _write_plugin(tmp_path, "duplicate", code=code)

    with pytest.raises(PluginLoadError, match="设置键重复"):
        load_plugins(in_tree_root=tmp_path)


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


@pytest.mark.parametrize("declaration", ["2", "True", "'1'"])
def test_incompatible_declaration_prevents_registration(tmp_path: Path, declaration: str) -> None:
    _write_plugin(
        tmp_path,
        "incompatible",
        code=f"PLUGIN_API_VERSION = {declaration}\ndef register(ctx):\n    raise AssertionError\n",
    )

    with pytest.raises(PluginLoadError, match="宿主支持整数 1"):
        load_plugins(in_tree_root=tmp_path)
    assert not plugins_are_loaded()
    assert "meridian.plugins.incompatible" not in sys.modules


def test_supported_declaration_loads(tmp_path: Path) -> None:
    _write_plugin(tmp_path, "compatible", code="PLUGIN_API_VERSION = 1\ndef register(ctx): pass\n")

    assert load_plugins(in_tree_root=tmp_path).ids() == ["compatible"]


def test_skip_external_failure_cleans_partial_package_and_keeps_others(tmp_path: Path) -> None:
    tree = tmp_path / "tree"
    extra = tmp_path / "extra"
    tree.mkdir()
    extra.mkdir()
    _write_plugin(tree, "builtin")
    broken = _write_plugin(
        extra,
        "broken",
        code="""\
from . import private

def register(ctx):
    ctx.register_live_kind("plugin_broken_first")
    raise SystemExit("private-token")
""",
    )
    (broken / "private.py").write_text("VALUE = 1\n", encoding="utf-8")
    _write_plugin(extra, "working")

    registry = load_plugins(in_tree_root=tree, extra_dir=extra, failure_mode="skip")

    assert registry.ids() == ["builtin", "working"]
    assert "meridian_ext_plugin_broken" not in sys.modules
    assert "meridian_ext_plugin_broken.private" not in sys.modules


def test_strict_replacement_restores_previous_modules_and_registry(tmp_path: Path) -> None:
    tree = tmp_path / "tree"
    extra = tmp_path / "extra"
    tree.mkdir()
    extra.mkdir()
    _write_plugin(tree, "builtin")
    prior = load_plugins(in_tree_root=tree)
    prior_builtin = sys.modules["meridian.plugins.builtin"]

    _write_plugin(extra, "aaa_works")
    _write_plugin(extra, "zzz_breaks", code="raise RuntimeError('private-token')\n")

    with pytest.raises(PluginLoadError, match="无法导入插件") as raised:
        load_plugins(in_tree_root=tree, extra_dir=extra)

    assert "private-token" not in str(raised.value)
    assert str(raised.value.__cause__) == "private-token"
    assert get_loaded_plugins() is prior
    assert sys.modules["meridian.plugins.builtin"] is prior_builtin
    assert "meridian_ext_plugin_aaa_works" not in sys.modules
    assert "meridian_ext_plugin_zzz_breaks" not in sys.modules


def test_skip_keeps_dynamic_factory_failures_strict(tmp_path: Path) -> None:
    tree = tmp_path / "tree"
    extra = tmp_path / "extra"
    tree.mkdir()
    extra.mkdir()
    _write_plugin(
        extra,
        "broken_factory",
        code="""\
def settings():
    raise RuntimeError("private-token")

def register(ctx):
    ctx.register_user_settings_factory(settings)
""",
    )

    with pytest.raises(PluginLoadError, match="用户设置工厂执行失败"):
        load_plugins(in_tree_root=tree, extra_dir=extra, failure_mode="skip")

    assert not plugins_are_loaded()
    assert "meridian_ext_plugin_broken_factory" not in sys.modules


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
