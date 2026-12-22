"""把 Context 里收集的 jobs / REST / MCP 接到宿主。"""

from __future__ import annotations

import functools
import inspect
from collections.abc import Sequence
from contextlib import suppress
from typing import Any

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.routing import APIRoute

from meridian.api.deps import _registered_plugin_scope_key, plugin_api_principal
from meridian.core.errors import NotFoundError, UnknownJobError
from meridian.core.job_registry import JOBS, JobRegistry, JobRegistryError
from meridian.core.job_registry import register as register_job
from meridian.jobs.handlers import discard_handler, get_handler, register_handler
from meridian.plugins.context import JobRegistration, PluginContext, plugin_is_enabled
from meridian.plugins.errors import PluginLoadError, PluginStartupError
from meridian.plugins.loader import get_loaded_plugins
from meridian.plugins.names import PLUGIN_JOB_PREFIX, mcp_tool_name, plugin_id_from_job_name
from meridian.plugins.search import validate_loaded_plugin_kinds


def require_plugin_enabled(plugin_id: str) -> Any:
    def _check() -> None:
        if not plugin_is_enabled(plugin_id):
            raise NotFoundError("插件不存在")

    return _check


def bind_plugin_log_context(plugin_id: str) -> Any:
    """插件 REST 请求绑定 source/plugin_id，供错误日志软区分。"""

    def _bind(request: Request) -> None:
        from meridian.core.logging import bind_request_context

        request.state.plugin_id = plugin_id
        bind_request_context(source="plugin", plugin_id=plugin_id)

    return _bind


def drop_plugin_jobs() -> None:
    for name in list(JOBS.names()):
        if name.startswith(PLUGIN_JOB_PREFIX):
            JOBS.discard(name)
            discard_handler(name)


def prepare_plugin_jobs() -> list[JobRegistration]:
    """先用临时注册表校验完整的任务装配，避免留下半注册的任务。"""
    registry = JobRegistry()
    existing_names = set(JOBS.names())
    for descriptor in JOBS.descriptors(include_hidden=True):
        if not descriptor.name.startswith(PLUGIN_JOB_PREFIX):
            registry.register(descriptor)
    jobs: list[JobRegistration] = []
    for loaded in get_loaded_plugins().plugins.values():
        try:
            for job in loaded.context.jobs:
                name = job.descriptor.name
                if plugin_id_from_job_name(name) != loaded.info.id:
                    raise JobRegistryError("任务名不属于当前插件")
                if not callable(job.handler):
                    raise JobRegistryError("任务 handler 必须可调用")
                registry.register(job.descriptor)
                if name not in existing_names:
                    with suppress(UnknownJobError):
                        if get_handler(name) is not job.handler:
                            raise JobRegistryError("任务 handler 与已有登记冲突")
                jobs.append(job)
        except (Exception, SystemExit) as exc:
            raise PluginStartupError(
                "插件任务登记失败，请检查任务名、重复项和调度参数。",
                stage="jobs",
                origin=loaded.info.origin,
                plugin_id=loaded.info.id,
            ) from exc
    try:
        registry.validate_dependencies()
    except JobRegistryError as exc:
        raise PluginStartupError(
            "任务依赖校验失败，请检查插件任务的 after 引用和依赖循环。",
            stage="jobs",
        ) from exc
    return jobs


def apply_plugin_jobs(jobs: Sequence[JobRegistration] | None = None) -> None:
    scheduled = prepare_plugin_jobs() if jobs is None else jobs
    drop_plugin_jobs()
    for job in scheduled:
        register_job(job.descriptor)
        register_handler(job.descriptor.name, job.handler)


def apply_plugin_search_live() -> None:
    """校验 search / live kind 前缀。禁用插件仍登记在 Context 上，查询时再跳过。"""
    validate_loaded_plugin_kinds()


def mount_plugin_http(app: FastAPI) -> None:
    for loaded in get_loaded_plugins().plugins.values():
        plugin_id = loaded.info.id
        try:
            _validate_plugin_routes(plugin_id, loaded.context)
            for router in loaded.context.routers:
                wrapped = APIRouter(
                    prefix=f"/api/v1/plugins/{plugin_id}",
                    dependencies=[
                        Depends(require_plugin_enabled(plugin_id)),
                        Depends(bind_plugin_log_context(plugin_id)),
                        Depends(plugin_api_principal),
                    ],
                )
                wrapped.include_router(router)
                app.include_router(wrapped)
        except (Exception, SystemExit) as exc:
            raise PluginStartupError(
                "插件 HTTP 路由装配失败，请检查路由类型及已登记的 API scope。",
                stage="http",
                origin=loaded.info.origin,
                plugin_id=plugin_id,
            ) from exc


def _validate_plugin_routes(plugin_id: str, context: PluginContext) -> None:
    """插件 HTTP 路由必须逐条声明已登记的权限 scope。"""
    registered = {item.key for item in context.api_permissions}
    for router in context.routers:
        for route in router.routes:
            if not isinstance(route, APIRoute):
                raise PluginLoadError(
                    f"HTTP 插件路由使用了不支持的类型 {type(route).__name__}，仅支持 FastAPI APIRoute",
                    plugin_id=plugin_id,
                )
            scopes = _route_scope_keys(route)
            invalid = scopes - registered
            if not scopes or invalid:
                detail = (
                    "未声明 API scope" if not scopes else f"引用未登记 API scope：{sorted(invalid)}"
                )
                raise PluginLoadError(
                    f"HTTP 路由 {route.path} {detail}",
                    plugin_id=plugin_id,
                )


def _route_scope_keys(route: APIRoute) -> set[str]:
    """读取路由依赖树登记的所有权限键。"""
    found: set[str] = set()
    pending = [route.dependant]
    while pending:
        dependant = pending.pop()
        scope_key = _registered_plugin_scope_key(dependant.call)
        if scope_key is not None:
            found.add(scope_key)
        pending.extend(dependant.dependencies)
    return found


def register_plugin_mcp_tools(server: Any) -> tuple[str, ...]:
    """向本次服务实例登记工具并返回写权限分类。"""
    names: set[str] = set()
    writes: list[str] = []
    for loaded in get_loaded_plugins().plugins.values():
        plugin_id = loaded.info.id
        try:
            for tool in loaded.context.mcp_tools:
                name = mcp_tool_name(plugin_id, tool.name)
                if not name.startswith(f"plugin_{plugin_id}_") or name in names:
                    raise ValueError("插件工具名越界或重复")
                names.add(name)
                if tool.write:
                    writes.append(name)
                guarded = _guard_mcp_tool(plugin_id, tool.handler)
                server.tool(name=name, description=tool.description or name)(guarded)
        except (Exception, SystemExit) as exc:
            raise PluginStartupError(
                "插件 MCP 工具装配失败，请检查工具命名、描述和回调签名。",
                stage="mcp",
                origin=loaded.info.origin,
                plugin_id=plugin_id,
            ) from exc
    return tuple(writes)


def _guard_mcp_tool(plugin_id: str, handler: Any) -> Any:
    from meridian.mcp.errors import wrap_domain

    if inspect.iscoroutinefunction(handler):

        @functools.wraps(handler)
        async def _async(*args: Any, **kwargs: Any) -> Any:
            if not plugin_is_enabled(plugin_id):
                wrap_domain(NotFoundError("插件不存在"))
            return await handler(*args, **kwargs)

        return _async

    @functools.wraps(handler)
    def _sync(*args: Any, **kwargs: Any) -> Any:
        if not plugin_is_enabled(plugin_id):
            wrap_domain(NotFoundError("插件不存在"))
        return handler(*args, **kwargs)

    return _sync
