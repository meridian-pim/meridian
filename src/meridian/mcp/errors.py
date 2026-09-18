"""把领域异常翻译成 MCP ``ToolError``（自然语言 + 稳定 code）。"""

from __future__ import annotations

from typing import NoReturn

from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import CallToolResult, TextContent

from meridian.core.errors import MeridianError, ReadOnlyCollectionError

WRITE_DISABLED_MESSAGE = (
    "MCP 写操作已关闭，请改用只读工具，或请管理员打开 mcp.write_enabled [mcp_write_disabled]"
)
READ_ONLY_HINT_ORIGINAL = (
    "这个集合是只读的（external 或 generated），"
    "请改用 calendar_list 里 writable=true 的日历（source_type=local）。"
    "当前令牌是原文视图，不能改覆盖层"
)
READ_ONLY_HINT_OVERLAY = (
    "这个集合的原文是只读的（external 或 generated）。"
    "覆盖后令牌可用现有写工具（event_update / event_delete / todo_*）经覆盖层修改，"
    "或用 overlay_upsert / overlay_clear"
)
READ_ONLY_HINT = READ_ONLY_HINT_ORIGINAL


def format_mcp_error(message: str, code: str) -> str:
    if f"[{code}]" in message:
        return message
    return f"{message} [{code}]"


def raise_tool_error(message: str, code: str) -> NoReturn:
    raise ToolError(format_mcp_error(message, code))


def tool_error_result(message: str, code: str) -> CallToolResult:
    """给 ServerMiddleware 用：在 ``tools/call`` 里返回 isError，而不是 JSON-RPC -32603。"""
    return CallToolResult(
        content=[TextContent(type="text", text=format_mcp_error(message, code))],
        is_error=True,
    )


def unknown_tool_result(name: str) -> CallToolResult:
    """与 SDK ``ToolError("Unknown tool: …")`` 同文案，避免被当成 HTTP 404。"""
    return CallToolResult(
        content=[TextContent(type="text", text=f"Unknown tool: {name}")],
        is_error=True,
    )


def read_only_hint() -> str:
    """覆盖后令牌提示走 overlay；原文令牌提示改用 local。无 principal 时用原文提示。"""
    try:
        from meridian.mcp.context import current_principal

        if current_principal().show_original:
            return READ_ONLY_HINT_ORIGINAL
        return READ_ONLY_HINT_OVERLAY
    except RuntimeError:
        return READ_ONLY_HINT_ORIGINAL


def raise_from_domain(exc: MeridianError) -> NoReturn:
    if isinstance(exc, ReadOnlyCollectionError):
        raise ToolError(format_mcp_error(f"{exc.message}。{read_only_hint()}", exc.code)) from exc
    raise ToolError(format_mcp_error(exc.message, exc.code)) from exc


def wrap_domain(exc: BaseException) -> NoReturn:
    """领域异常转 ToolError；其它异常原样冒泡。永不返回。"""
    if isinstance(exc, MeridianError):
        raise_from_domain(exc)
    if isinstance(exc, ToolError):
        raise exc
    raise exc
