"""把官方 MCP SDK 的 Streamable HTTP 挂到 ``/mcp``。"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from typing import Any

from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from starlette.routing import Route

from meridian import __version__
from meridian.mcp.auth import McpHttpGuard, McpProtocolMiddleware
from meridian.mcp.tools import register_all

HostApp = Any


def build_mcp_server() -> tuple[MCPServer[Any], tuple[str, ...]]:
    """构建 MCP 服务及本次登记的插件写工具名单。"""
    server: MCPServer[Any] = MCPServer(
        name="meridian",
        version=__version__,
        instructions=(
            "Meridian 个人日历 / 待办 / 联系人。时间请用 ISO 8601 或 today / tomorrow / "
            "this week / next N days。写操作可带 client_token 以保证幂等。"
            "覆盖后令牌（默认）的主查询已叠覆盖层，可用写工具经覆盖层改只读日历；"
            "原文令牌看到 raw 数据，只读集合不能写入。"
        ),
        middleware=[McpProtocolMiddleware()],
    )
    register_all(server)
    from meridian.plugins.mount import register_plugin_mcp_tools

    return server, register_plugin_mcp_tools(server)


def _disabled_transport_security() -> TransportSecuritySettings:
    """DNS rebinding 由 ``McpHttpGuard`` 按注册表热开关检查，这里关掉 SDK 默认的 localhost 限制。"""
    return TransportSecuritySettings(enable_dns_rebinding_protection=False)


def mount_mcp(app: HostApp) -> tuple[str, ...]:
    """始终挂载 ``/mcp``；是否对外服务由守卫读 ``mcp.enabled``。"""
    server, write_tools = build_mcp_server()
    inner = server.streamable_http_app(
        streamable_http_path="/mcp",
        host="127.0.0.1",
        transport_security=_disabled_transport_security(),
        json_response=False,
        stateless_http=False,
    )
    app.state.mcp_server = server
    app.state.mcp_http_app = inner
    # Mount("/mcp") 匹配的是 /mcp/{path}，精确 /mcp 会 404。用 Route 挂原路径。
    app.router.routes.append(
        Route(
            "/mcp",
            endpoint=McpHttpGuard(inner),
            methods=["GET", "POST", "DELETE", "PUT", "PATCH", "HEAD", "OPTIONS"],
        )
    )
    return write_tools


@asynccontextmanager
async def mcp_lifespan(app: HostApp) -> AsyncIterator[None]:
    """在宿主 lifespan 里跑 StreamableHTTP session manager。"""
    inner = getattr(app.state, "mcp_http_app", None)
    if inner is None:
        yield
        return
    async with inner.router.lifespan_context(inner):
        yield


def nest_lifespan(host_lifespan: Any) -> Any:
    """把 MCP session manager 嵌进已有 FastAPI lifespan。"""

    @asynccontextmanager
    async def combined(app: HostApp) -> AsyncIterator[None]:
        async with AsyncExitStack() as stack:
            await stack.enter_async_context(host_lifespan(app))
            inner = getattr(app.state, "mcp_http_app", None)
            if inner is not None:
                await stack.enter_async_context(inner.router.lifespan_context(inner))
            yield

    return combined
