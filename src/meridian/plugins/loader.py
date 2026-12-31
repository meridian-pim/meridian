"""从一等目录和 ``MERIDIAN_PLUGINS_DIR`` 加载插件。"""

from __future__ import annotations

import hashlib
import importlib.util
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from types import ModuleType

from meridian.core.logging import get_logger
from meridian.plugins.context import (
    LoadedPlugin,
    PluginContext,
    PluginRegistry,
    validate_visible_when_references,
)
from meridian.plugins.errors import PluginLoadError, PluginStartupError
from meridian.plugins.manifest import (
    PLUGIN_API_VERSION,
    PLUGIN_ID_RE,
    PluginFailureMode,
    PluginInfo,
    PluginOrigin,
)

_IN_TREE_ROOT = Path(__file__).resolve().parent
_EXT_MODULE_PREFIX = "meridian_ext_plugin_"

log = get_logger(__name__)
_LOADED: PluginRegistry | None = None
_PREPARING: ContextVar[PluginRegistry | None] = ContextVar("plugins_preparing", default=None)


def in_tree_plugins_root() -> Path:
    return _IN_TREE_ROOT


def get_loaded_plugins() -> PluginRegistry:
    preparing = _PREPARING.get()
    if preparing is not None:
        return preparing
    return _LOADED if _LOADED is not None else PluginRegistry()


def plugins_are_loaded() -> bool:
    """判断完整的插件登记流程是否已经结束。"""
    return _LOADED is not None


def reset_loaded_plugins() -> None:
    global _LOADED
    from meridian.mcp.auth import set_plugin_write_tools
    from meridian.plugins.mount import drop_plugin_jobs

    drop_plugin_jobs()
    set_plugin_write_tools(())
    _LOADED = None


def load_plugins(
    *,
    in_tree_root: Path | None = None,
    extra_dir: Path | None = None,
    safe_mode: bool = False,
    failure_mode: PluginFailureMode = "strict",
) -> PluginRegistry:
    """登记并公布插件。严格模式下失败会保留此前可用的注册表。"""
    with prepare_plugins(
        in_tree_root=in_tree_root,
        extra_dir=extra_dir,
        safe_mode=safe_mode,
        failure_mode=failure_mode,
    ) as registry:
        return registry


@contextmanager
def prepare_plugins(
    *,
    in_tree_root: Path | None = None,
    extra_dir: Path | None = None,
    safe_mode: bool = False,
    failure_mode: PluginFailureMode = "strict",
) -> Iterator[PluginRegistry]:
    """暂存登记和装配结果，完整通过后再公布。"""
    global _LOADED
    registry = PluginRegistry(recovering=safe_mode)
    previous_modules: dict[str, dict[str, ModuleType]] = {}
    committed = False
    try:
        tree = in_tree_root if in_tree_root is not None else _IN_TREE_ROOT
        _load_source(registry, tree, origin="in-tree", previous_modules=previous_modules)
        if safe_mode:
            log.info("meridian.plugins.safe_mode")
        elif extra_dir is not None:
            _load_source(
                registry,
                extra_dir,
                origin="dir",
                previous_modules=previous_modules,
                skip_failed=failure_mode == "skip",
            )

        # 用户设置工厂会通过宿主 API 读取其他插件的注册项和内置定义。
        token = _PREPARING.set(registry)
        try:
            for loaded in registry.plugins.values():
                try:
                    loaded.context.resolve_user_settings()
                except (Exception, SystemExit) as exc:
                    raise PluginStartupError(
                        "用户设置工厂执行失败，请检查描述符、设置键重复和显示条件。",
                        stage="user_settings",
                        origin=loaded.info.origin,
                        plugin_id=loaded.info.id,
                    ) from exc
            yield registry
        finally:
            _PREPARING.reset(token)
        _LOADED = registry
        committed = True
    finally:
        if not committed:
            for module_name, previous in previous_modules.items():
                _restore_modules(module_name, previous)


def _load_source(
    registry: PluginRegistry,
    root: Path,
    *,
    origin: PluginOrigin,
    previous_modules: dict[str, dict[str, ModuleType]],
    skip_failed: bool = False,
) -> None:
    try:
        if origin == "dir" and not root.exists():
            return
        paths = _iter_plugin_dirs(root)
    except OSError as exc:
        raise PluginStartupError(
            "无法扫描插件根目录，请检查路径及目录读取权限。",
            stage="discovery",
            origin=origin,
        ) from exc

    for path in paths:
        plugin_id = path.name
        if origin == "dir" and (
            (path / "meridian.toml").exists()
            or ((path / "plugin.py").is_file() and not (path / "__init__.py").exists())
        ):
            from meridian.plugins.declarations import SDKVersionError
            from meridian.plugins.isolated import load_isolated

            try:
                registry.add(load_isolated(path))
            except Exception as exc:
                registry.recovering = True
                registry.unavailable[plugin_id] = (
                    str(exc)
                    if isinstance(exc, SDKVersionError)
                    else "请检查清单、SDK 版本和插件虚拟环境"
                )
                log.warning(
                    "meridian.plugins.isolated_unavailable",
                    plugin_id=plugin_id,
                    error_type=type(exc).__name__,
                )
            continue
        module_name = _module_name(plugin_id, origin)
        try:
            _load_candidate(registry, path, origin, module_name, previous_modules)
        except PluginStartupError as exc:
            if not skip_failed:
                raise
            previous = previous_modules.pop(module_name, None)
            if previous is not None:
                _restore_modules(module_name, previous)
            registry.recovering = True
            exc.report(log.warning, "meridian.plugins.skipped")


def _load_candidate(
    registry: PluginRegistry,
    path: Path,
    origin: PluginOrigin,
    module_name: str,
    previous_modules: dict[str, dict[str, ModuleType]],
) -> None:
    plugin_id = path.name
    if PLUGIN_ID_RE.fullmatch(plugin_id) is None:
        raise PluginStartupError(
            "非法插件 id，请检查目录名是否匹配 ^[a-z][a-z0-9_]*$。",
            stage="discovery",
            origin=origin,
        )
    if registry.get(plugin_id) is not None:
        raise PluginStartupError(
            "重复插件 id，请检查内置和外部插件是否同名。",
            stage="discovery",
            origin=origin,
            plugin_id=plugin_id,
        )

    try:
        has_init = (path / "__init__.py").is_file()
    except OSError as exc:
        raise PluginStartupError(
            "无法读取插件入口，请检查目录及文件权限。",
            stage="discovery",
            origin=origin,
            plugin_id=plugin_id,
        ) from exc
    if not has_init:
        raise PluginStartupError(
            "缺少 __init__.py，请检查插件目录结构。",
            stage="discovery",
            origin=origin,
            plugin_id=plugin_id,
        )

    previous_modules[module_name] = _remove_modules(module_name)
    try:
        module = _import_plugin_module(module_name, path)
    except (Exception, SystemExit) as exc:
        raise PluginStartupError(
            "无法导入插件，请检查插件入口及 Python 依赖。",
            stage="import",
            origin=origin,
            plugin_id=plugin_id,
        ) from exc

    # 从模块命名空间读取静态声明，避免模块的 __getattr__ 在兼容性检查中执行。
    manifest = vars(module)
    api_version = manifest.get("PLUGIN_API_VERSION", PLUGIN_API_VERSION)
    if type(api_version) is not int or api_version != PLUGIN_API_VERSION:
        raise PluginStartupError(
            f"不兼容的 PLUGIN_API_VERSION，宿主支持整数 {PLUGIN_API_VERSION}。",
            stage="compatibility",
            origin=origin,
            plugin_id=plugin_id,
        )

    try:
        register = getattr(module, "register", None)
    except (Exception, SystemExit) as exc:
        raise PluginStartupError(
            "无法读取 register(ctx)，请检查插件入口。",
            stage="register",
            origin=origin,
            plugin_id=plugin_id,
        ) from exc
    if not callable(register):
        raise PluginStartupError(
            "没有 callable register(ctx)，请检查插件入口。",
            stage="register",
            origin=origin,
            plugin_id=plugin_id,
        )
    try:
        info = PluginInfo(
            id=plugin_id,
            name=str(getattr(module, "PLUGIN_NAME", plugin_id)),
            version=str(getattr(module, "PLUGIN_VERSION", "0.0.0")),
            origin=origin,
            path=path,
        )
        context = PluginContext(info)
        register(context)
        if context.mcp_tools:
            context.mcp_revision = hashlib.sha256((path / "__init__.py").read_bytes()).hexdigest()
        validate_visible_when_references(context.user_settings, plugin_id)
        validate_visible_when_references(context.admin_settings, plugin_id)
    except (Exception, SystemExit) as exc:
        raise PluginStartupError(
            "register() 失败，请检查插件入口及注册项。",
            stage="register",
            origin=origin,
            plugin_id=plugin_id,
            detail=exc if isinstance(exc, PluginLoadError) else None,
        ) from exc
    registry.add(LoadedPlugin(info=info, context=context, module=module))


def _iter_plugin_dirs(root: Path) -> list[Path]:
    return [
        child
        for child in sorted(root.iterdir(), key=lambda item: item.name)
        if not child.name.startswith(("_", ".")) and child.is_dir()
    ]


def _module_name(plugin_id: str, origin: PluginOrigin) -> str:
    if origin == "in-tree":
        # 一等也按路径 exec，测试可以把 in_tree_root 指到临时目录。
        return f"meridian.plugins.{plugin_id}"
    return f"{_EXT_MODULE_PREFIX}{plugin_id}"


def _remove_modules(module_name: str) -> dict[str, ModuleType]:
    prefix = f"{module_name}."
    return {
        name: sys.modules.pop(name)
        for name in tuple(sys.modules)
        if name == module_name or name.startswith(prefix)
    }


def _restore_modules(module_name: str, previous: dict[str, ModuleType]) -> None:
    _remove_modules(module_name)
    sys.modules.update(previous)


def _import_plugin_module(module_name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        module_name,
        path / "__init__.py",
        submodule_search_locations=[str(path)],
    )
    if spec is None or spec.loader is None:
        raise ImportError("无法创建插件模块")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module
