"""MCP Bearer 鉴权：ASGI 守卫 + SDK ServerMiddleware。

ASGI 层负责 404（mcp.enabled=false）、401、限速，不把协议细节泄露给匿名调用。
ServerMiddleware 与工具 handler 同一 task，从请求头再解析 principal 写入 ContextVar。
"""

from __future__ import annotations

import ipaddress
import json
from collections.abc import Sequence
from typing import Any, cast

from mcp.server.context import CallNext, HandlerResult, ServerRequestContext
from starlette.types import Receive, Scope, Send

from meridian.core.errors import RateLimitedError
from meridian.core.logging import get_logger
from meridian.core.rate_limit import AuthRateLimiter
from meridian.domain.app_settings.service import load_live_snapshot
from meridian.domain.audit.service import AuditService
from meridian.domain.audit.throttle import try_record_rate_limited
from meridian.domain.mcp_tokens.service import McpTokenService
from meridian.domain.plugin_settings.service import PluginSettingsService
from meridian.domain.users.service import UserService
from meridian.mcp.context import (
    McpPrincipal,
    get_session_factory,
    reset_request_context,
    set_request_context,
)
from meridian.mcp.errors import WRITE_DISABLED_MESSAGE, tool_error_result, unknown_tool_result
from meridian.mcp.settings import effective_mcp_enabled
from meridian.plugins.loader import get_loaded_plugins
from meridian.plugins.names import mcp_tool_name

log = get_logger("meridian.mcp.auth")

WRITE_TOOLS: frozenset[str] = frozenset(
    {
        "event_create",
        "event_update",
        "event_delete",
        "event_restore",
        "todo_create",
        "todo_update",
        "todo_complete",
        "todo_delete",
        "todo_restore",
        "contact_create",
        "contact_update",
        "contact_delete",
        "contact_restore",
        "comment_create",
        "comment_update",
        "comment_delete",
        "overlay_upsert",
        "overlay_clear",
    }
)
OVERLAY_TOOLS: frozenset[str] = frozenset(
    {
        "overlay_status",
        "overlay_search_original",
        "overlay_upsert",
        "overlay_clear",
    }
)
_PLUGIN_WRITE_TOOLS: frozenset[str] = frozenset()


def set_plugin_write_tools(names: Sequence[str]) -> None:
    """装配插件 MCP 时刷新。默认把插件工具当写操作，除非登记 ``write=False``。"""
    global _PLUGIN_WRITE_TOOLS
    _PLUGIN_WRITE_TOOLS = frozenset(names)


def is_write_tool(name: str) -> bool:
    return name in WRITE_TOOLS or name in _PLUGIN_WRITE_TOOLS


def overlay_tools_exposed(principal: McpPrincipal, runtime: Any) -> bool:
    return (not principal.show_original) and bool(runtime.mcp.overlay_tools_enabled)


def filter_hidden_overlay_tools(result: HandlerResult) -> HandlerResult:
    """从 ``tools/list`` 结果里拿掉 overlay_*。"""
    return _filter_hidden_tools(result, OVERLAY_TOOLS)


def _filter_hidden_tools(result: HandlerResult, hidden: frozenset[str]) -> HandlerResult:
    tools_attr = getattr(result, "tools", None)
    copier = getattr(result, "model_copy", None)
    if tools_attr is not None and callable(copier) and not isinstance(result, dict):
        kept = [tool for tool in tools_attr if getattr(tool, "name", None) not in hidden]
        return cast(HandlerResult, copier(update={"tools": kept}))
    if isinstance(result, dict):
        tools = result.get("tools")
        if isinstance(tools, list):
            kept_list: list[Any] = []
            for tool in tools:
                name = tool.get("name") if isinstance(tool, dict) else getattr(tool, "name", None)
                if name not in hidden:
                    kept_list.append(tool)
            return {**result, "tools": kept_list}
    return result


def _plugin_tool_owners() -> dict[str, str]:
    return {
        mcp_tool_name(plugin_id, tool.name): plugin_id
        for plugin_id, item in get_loaded_plugins().plugins.items()
        for tool in item.context.mcp_tools
    }


_JSON_404: dict[str, object] = {"detail": "Not Found"}
_mcp_limiter: AuthRateLimiter | None = None


def reset_mcp_limiter() -> None:
    """测试用：丢掉 MCP 专用限流器。"""
    global _mcp_limiter
    _mcp_limiter = None


def get_mcp_limiter(
    *, max_per_minute: int, max_failures: int, lockout_seconds: int
) -> AuthRateLimiter:
    global _mcp_limiter
    if _mcp_limiter is None:
        _mcp_limiter = AuthRateLimiter(
            max_per_minute=max_per_minute,
            max_failures=max_failures,
            lockout_seconds=lockout_seconds,
        )
    else:
        _mcp_limiter.reconfigure(
            max_per_minute=max_per_minute,
            max_failures=max_failures,
            lockout_seconds=lockout_seconds,
        )
    return _mcp_limiter


def _split_csv(raw: str) -> list[str]:
    return [item.strip() for item in raw.split(",") if item.strip()]


def _client_ip(scope: Scope) -> str | None:
    client = scope.get("client")
    if not isinstance(client, (list, tuple)) or not client:
        return None
    host = client[0]
    return str(host) if host else None


def _header(scope: Scope, name: str) -> str | None:
    key = name.lower().encode("ascii")
    for header_name, header_value in scope.get("headers", []):
        if header_name == key:
            return cast(str, header_value.decode("latin-1"))
    return None


def _host_allowed(host: str | None, patterns: list[str]) -> bool:
    if not patterns:
        return True
    if not host:
        return False
    hostname = host.split(":")[0]
    for pattern in patterns:
        if pattern.endswith(":*"):
            if hostname == pattern[:-2] or host.startswith(pattern[:-1]):
                return True
        elif host == pattern or hostname == pattern:
            return True
    return False


def _origin_allowed(origin: str | None, patterns: list[str]) -> bool:
    if not patterns:
        return True
    if not origin:
        return True
    return origin in patterns


def _as_inet(value: str | None) -> str | None:
    if value is None or value == "":
        return None
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return None
    return value


def _extract_bearer(authorization: str | None) -> str | None:
    if authorization is None:
        return None
    scheme, _, remainder = authorization.partition(" ")
    if scheme.lower() != "bearer" or not remainder.strip():
        return None
    return remainder.strip()


async def _send_json(send: Send, status: int, payload: dict[str, object]) -> None:
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = [
        (b"content-type", b"application/json; charset=utf-8"),
        (b"content-length", str(len(raw)).encode("ascii")),
    ]
    if status == 401:
        headers.append((b"www-authenticate", b"Bearer"))
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": raw})


class McpHttpGuard:
    """挂在 ``/mcp`` 上的 ASGI 包装：404 / 401 / 限速 / DNS rebinding。"""

    def __init__(self, inner: Any) -> None:
        self.inner = inner

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.inner(scope, receive, send)
            return
        factory = get_session_factory()
        runtime = await load_live_snapshot(factory)
        if not effective_mcp_enabled(runtime):
            await _send_json(send, 404, _JSON_404)
            return

        host = _header(scope, "host")
        origin = _header(scope, "origin")
        allowed_hosts = _split_csv(runtime.mcp.allowed_hosts)
        allowed_origins = _split_csv(runtime.mcp.allowed_origins)
        if not _host_allowed(host, allowed_hosts) or not _origin_allowed(origin, allowed_origins):
            await _send_json(
                send,
                400,
                {
                    "error": {
                        "code": "invalid_payload",
                        "message": "Host/Origin 不被允许",
                        "detail": {},
                    }
                },
            )
            return

        limiter = get_mcp_limiter(
            max_per_minute=runtime.mcp.rate_limit_per_minute,
            max_failures=runtime.auth.login_max_attempts,
            lockout_seconds=runtime.auth.login_lockout_seconds,
        )
        ip = _client_ip(scope) or "unknown"
        ip_key = f"mcp|{ip}"
        try:
            limiter.check(ip_key)
        except RateLimitedError as exc:
            await try_record_rate_limited(
                factory,
                exc,
                source="mcp",
                ip=_as_inet(None if ip == "unknown" else ip),
                user_agent=_header(scope, "user-agent"),
            )
            await _send_json(
                send,
                429,
                {"error": {"code": "rate_limited", "message": "请求过于频繁", "detail": {}}},
            )
            return

        token = _extract_bearer(_header(scope, "authorization"))
        if token is None:
            limiter.record_failure(ip_key)
            await _send_json(
                send,
                401,
                {
                    "error": {
                        "code": "authentication_failed",
                        "message": "需要 Authorization: Bearer <token>",
                        "detail": {},
                    }
                },
            )
            return

        async with factory() as session:
            verified = await McpTokenService().verify(session, token)
            if verified is None:
                await session.rollback()
                limiter.record_failure(ip_key)
                await _send_json(
                    send,
                    401,
                    {
                        "error": {
                            "code": "authentication_failed",
                            "message": "MCP token 无效或已吊销",
                            "detail": {},
                        }
                    },
                )
                return
            await session.commit()

        token_key = f"mcp-token|{verified.token_id}"
        try:
            limiter.check(token_key)
        except RateLimitedError as exc:
            await try_record_rate_limited(
                factory,
                exc,
                source="mcp",
                ip=_as_inet(None if ip == "unknown" else ip),
                user_agent=_header(scope, "user-agent"),
            )
            await _send_json(
                send,
                429,
                {"error": {"code": "rate_limited", "message": "请求过于频繁", "detail": {}}},
            )
            return
        limiter.record_success(ip_key)
        limiter.record_success(token_key)
        await self.inner(scope, receive, send)


class McpProtocolMiddleware:
    """在工具 handler 所在 task 里绑定 principal，并写 audit_log。"""

    async def __call__(
        self,
        ctx: ServerRequestContext[Any, Any],
        call_next: CallNext,
    ) -> HandlerResult:
        headers = getattr(ctx.request, "headers", None)
        authorization = None
        user_agent = None
        if headers is not None:
            authorization = headers.get("authorization")
            user_agent = headers.get("user-agent")
        token = _extract_bearer(authorization)
        if token is None:
            return tool_error_result("需要 Authorization: Bearer <token>", "authentication_failed")

        tool_name = None
        if ctx.method == "tools/call":
            params = ctx.params or {}
            raw_name = params.get("name")
            tool_name = raw_name if isinstance(raw_name, str) else None
        tool_owners = _plugin_tool_owners() if ctx.method in {"tools/list", "tools/call"} else {}
        hidden_tools: frozenset[str] = frozenset()

        factory = get_session_factory()
        async with factory() as session:
            verified = await McpTokenService().verify(session, token)
            if verified is None:
                await session.rollback()
                return tool_error_result("MCP token 无效或已吊销", "authentication_failed")
            user = await UserService().get_active(session, verified.user_id)
            from meridian.domain.app_settings.service import AppSettingsService

            runtime = await AppSettingsService().get_snapshot(session)
            if tool_owners and (ctx.method == "tools/list" or tool_name in tool_owners):
                enabled = await PluginSettingsService().enabled_plugin_ids_for_user(
                    session, user.id
                )
                hidden_tools = frozenset(
                    name for name, plugin_id in tool_owners.items() if plugin_id not in enabled
                )
            await session.commit()

        ip = None
        request = ctx.request
        if request is not None:
            client = getattr(request, "client", None)
            if client is not None:
                ip = getattr(client, "host", None)

        principal = McpPrincipal(
            user_id=user.id,
            token_id=verified.token_id,
            username=user.username,
            tzid=user.default_tzid,
            week_start=int(user.week_start),
            label=verified.label,
            client_ip=_as_inet(ip),
            user_agent=user_agent,
            show_original=verified.show_original,
        )
        tokens = set_request_context(principal, runtime)
        try:
            if tool_name is not None and (
                tool_name in hidden_tools
                or (tool_name in OVERLAY_TOOLS and not overlay_tools_exposed(principal, runtime))
            ):
                await _audit_standalone(
                    principal,
                    action=f"mcp.{tool_name}",
                    ok=False,
                    detail={"reason": "unknown_tool"},
                )
                return unknown_tool_result(tool_name)
            if tool_name is not None and is_write_tool(tool_name) and not runtime.mcp.write_enabled:
                await _audit_standalone(
                    principal,
                    action=f"mcp.{tool_name}",
                    ok=False,
                    detail={"reason": "mcp_write_disabled"},
                )
                return tool_error_result(WRITE_DISABLED_MESSAGE, "mcp_write_disabled")
            try:
                result = await call_next(ctx)
            except Exception as exc:
                await _audit_standalone(
                    principal,
                    action=f"mcp.{tool_name or ctx.method}",
                    ok=False,
                    detail={"error": str(exc)[:500]},
                )
                raise
            if ctx.method == "tools/list":
                if not overlay_tools_exposed(principal, runtime):
                    hidden_tools |= OVERLAY_TOOLS
                if hidden_tools:
                    result = _filter_hidden_tools(result, hidden_tools)
            await _audit_standalone(
                principal,
                action=f"mcp.{tool_name or ctx.method}",
                ok=True,
            )
            return result
        finally:
            reset_request_context(*tokens)


async def _audit_standalone(
    principal: McpPrincipal,
    *,
    action: str,
    ok: bool,
    detail: dict[str, object] | None = None,
) -> None:
    """单独开 session 写审计，避免被工具事务回滚带走。"""
    payload = {"ok": ok, **(detail or {})}
    factory = get_session_factory()
    try:
        async with factory() as session:
            await AuditService().record(
                session,
                action=action,
                actor_type="agent",
                user_id=principal.user_id,
                source="mcp",
                ip=principal.client_ip,
                user_agent=principal.user_agent,
                detail=payload,
            )
            await session.commit()
    except Exception:
        log.exception("mcp.audit_failed", action=action)
