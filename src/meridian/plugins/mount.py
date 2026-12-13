"""把 Context 里收集的 jobs / REST / MCP 接到宿主。"""

from __future__ import annotations

import functools
import inspect
from typing import Any

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.routing import APIRoute

from meridian.api.deps import _registered_plugin_scope_key, plugin_api_principal
from meridian.core.errors import NotFoundError
from meridian.core.job_registry import JOBS
from meridian.core.job_registry import register as register_job
from meridian.jobs.handlers import discard_handler, register_handler
from meridian.plugins.context import PluginContext, plugin_is_enabled
from meridian.plugins.errors import PluginLoadError
from meridian.plugins.loader import get_loaded_plugins
from meridian.plugins.names import PLUGIN_JOB_PREFIX, mcp_tool_name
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
    from meridian.mcp.auth import set_plugin_write_tools

    set_plugin_write_tools(())


def apply_plugin_jobs() -> None:
    drop_plugin_jobs()
    for loaded in get_loaded_plugins().plugins.values():
        for job in loaded.context.jobs:
            register_job(job.descriptor)
            register_handler(job.descriptor.name, job.handler)


def apply_plugin_search_live() -> None:
    """校验 search / live kind 前缀。禁用插件仍登记在 Context 上，查询时再跳过。"""
    validate_loaded_plugin_kinds()


def mount_plugin_http(app: FastAPI) -> None:
    for loaded in get_loaded_plugins().plugins.values():
        plugin_id = loaded.info.id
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


def register_plugin_mcp_tools(server: Any) -> None:
    from meridian.mcp.auth import set_plugin_write_tools

    writes: list[str] = []
    for loaded in get_loaded_plugins().plugins.values():
        plugin_id = loaded.info.id
        for tool in loaded.context.mcp_tools:
            name = mcp_tool_name(plugin_id, tool.name)
            if tool.write:
                writes.append(name)
            guarded = _guard_mcp_tool(plugin_id, tool.handler)
            server.tool(name=name, description=tool.description or name)(guarded)
    set_plugin_write_tools(writes)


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
