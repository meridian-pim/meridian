"""从一等目录和 ``MERIDIAN_PLUGINS_DIR`` 加载插件。"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

from meridian.plugins.context import (
    LoadedPlugin,
    PluginContext,
    PluginRegistry,
    validate_visible_when_references,
)
from meridian.plugins.errors import PluginLoadError
from meridian.plugins.manifest import PLUGIN_ID_RE, PluginInfo, PluginOrigin

_IN_TREE_ROOT = Path(__file__).resolve().parent
_EXT_MODULE_PREFIX = "meridian_ext_plugin_"

_LOADED: PluginRegistry | None = None


def in_tree_plugins_root() -> Path:
    return _IN_TREE_ROOT


def get_loaded_plugins() -> PluginRegistry:
    return _LOADED if _LOADED is not None else PluginRegistry()


def plugins_are_loaded() -> bool:
    """判断完整的插件登记流程是否已经结束。"""
    return _LOADED is not None


def reset_loaded_plugins() -> None:
    global _LOADED
    from meridian.plugins.mount import drop_plugin_jobs

    drop_plugin_jobs()
    _LOADED = None


def load_plugins(
    *,
    in_tree_root: Path | None = None,
    extra_dir: Path | None = None,
) -> PluginRegistry:
    """扫描并 ``register``。失败则抛 ``PluginLoadError``，由启动路径转成退出。"""
    global _LOADED
    registry = PluginRegistry()
    tree = in_tree_root if in_tree_root is not None else _IN_TREE_ROOT
    _load_source(registry, tree, origin="in-tree")
    if extra_dir is not None:
        _load_source(registry, extra_dir, origin="dir")
    _LOADED = registry
    try:
        for loaded in registry.plugins.values():
            loaded.context.resolve_user_settings()
    except Exception:
        _LOADED = None
        raise
    return registry


def _load_source(registry: PluginRegistry, root: Path, *, origin: PluginOrigin) -> None:
    if origin == "dir" and not root.exists():
        return
    if not root.is_dir():
        raise PluginLoadError(f"插件目录不是文件夹：{root}")
    for path in _iter_plugin_dirs(root):
        plugin_id = path.name
        if PLUGIN_ID_RE.fullmatch(plugin_id) is None:
            raise PluginLoadError(
                f"非法插件 id {plugin_id!r}（目录 {path}）：必须匹配 ^[a-z][a-z0-9_]*$",
                plugin_id=plugin_id,
            )
        init = path / "__init__.py"
        if not init.is_file():
            raise PluginLoadError(
                f"插件 {plugin_id} 缺少 __init__.py（{path}）",
                plugin_id=plugin_id,
            )
        module = _import_plugin_module(plugin_id, path, origin=origin)
        register = getattr(module, "register", None)
        if not callable(register):
            raise PluginLoadError(
                f"插件 {plugin_id} 没有 callable register(ctx)",
                plugin_id=plugin_id,
            )
        name = str(getattr(module, "PLUGIN_NAME", plugin_id))
        version = str(getattr(module, "PLUGIN_VERSION", "0.0.0"))
        info = PluginInfo(
            id=plugin_id,
            name=name,
            version=version,
            origin=origin,
            path=path,
        )
        context = PluginContext(info)
        try:
            register(context)
        except PluginLoadError:
            raise
        except Exception as exc:
            raise PluginLoadError(
                f"插件 {plugin_id} 的 register() 失败：{exc}",
                plugin_id=plugin_id,
            ) from exc
        validate_visible_when_references(context.user_settings, plugin_id)
        validate_visible_when_references(context.admin_settings, plugin_id)
        registry.add(LoadedPlugin(info=info, context=context, module=module))


def _iter_plugin_dirs(root: Path) -> list[Path]:
    dirs: list[Path] = []
    for child in sorted(root.iterdir(), key=lambda item: item.name):
        if not child.is_dir():
            continue
        if child.name.startswith("_") or child.name.startswith("."):
            continue
        if child.name == "__pycache__":
            continue
        dirs.append(child)
    return dirs


def _import_plugin_module(
    plugin_id: str,
    path: Path,
    *,
    origin: PluginOrigin,
) -> ModuleType:
    # 一等也按路径 exec，测试才能把 in_tree_root 指到临时目录。
    # 模块名仍挂在 meridian.plugins 下，和 ``import meridian.plugins.<id>`` 一致。
    if origin == "in-tree":
        module_name = f"meridian.plugins.{plugin_id}"
    else:
        module_name = f"{_EXT_MODULE_PREFIX}{plugin_id}"
    if module_name in sys.modules:
        del sys.modules[module_name]
    spec = importlib.util.spec_from_file_location(
        module_name,
        path / "__init__.py",
        submodule_search_locations=[str(path)],
    )
    if spec is None or spec.loader is None:
        raise PluginLoadError(f"无法加载插件 {plugin_id}（{path}）", plugin_id=plugin_id)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception as exc:
        sys.modules.pop(module_name, None)
        raise PluginLoadError(
            f"无法导入插件 {plugin_id}：{exc}",
            plugin_id=plugin_id,
        ) from exc
    return module
