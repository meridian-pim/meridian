"""DAV 请求调试日志中间件（在 ``main.py`` 里按路径挂载）。

关闭时只读缓存里的 ``dav.debug_log`` 布尔值，不读 body、不分配日志行。
开启时截断存储请求/响应体；写库失败只记日志，不传给 DAV 客户端。
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from typing import Any

from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from starlette.responses import Response

from meridian.core.logging import get_logger
from meridian.dav.client_stats import record_hit
from meridian.db.session import session_scope
from meridian.domain.app_settings.service import load_live_snapshot
from meridian.domain.dav_debug.service import DavRequestLogService, decode_capped

log = get_logger("meridian.dav")

# 只从请求头里取这些。永远不要改成黑名单——调试日志会被管理员在浏览器里打开。
_DEPTH_HEADER = "depth"
_USER_AGENT_HEADER = "user-agent"


def _declared_content_length(request: Request) -> int | None:
    raw = request.headers.get("content-length")
    if raw is None or raw == "":
        return None
    try:
        value = int(raw)
    except ValueError:
        return None
    if value < 0:
        return None
    return value


def _duration_ms(started: float) -> int:
    return min(2_147_483_647, max(0, round((time.perf_counter() - started) * 1000)))


async def _read_request_body(request: Request, max_resource_size: int) -> str:
    """缓存请求体供下游 handler 再读；只把截断后的文本写入日志。

    ``Content-Length`` 已超过 ``dav.max_resource_size`` 时不在这里缓冲，
    让 handler 自己 413，避免调试开关改变协议行为。
    """
    declared = _declared_content_length(request)
    if declared is not None and declared > max_resource_size:
        return f"[omitted: Content-Length {declared} exceeds dav.max_resource_size]"
    try:
        raw = await request.body()
    except Exception as exc:
        log.warning("meridian.dav.debug_log_read_body_failed", error=str(exc))
        return ""
    return decode_capped(raw)


async def _materialize_response(response: Response) -> tuple[Response, str]:
    """读完下游 body 以便截断入库，再把完整响应用新 Response 交回客户端。"""
    iterator = getattr(response, "body_iterator", None)
    if iterator is None:
        raw = getattr(response, "body", None)
        body = raw if isinstance(raw, bytes) else b""
        return response, decode_capped(body)

    chunks: list[bytes] = []
    async for chunk in iterator:
        if isinstance(chunk, memoryview):
            chunks.append(chunk.tobytes())
        elif isinstance(chunk, bytes):
            chunks.append(chunk)
        elif isinstance(chunk, str):
            chunks.append(chunk.encode("utf-8"))
        elif isinstance(chunk, dict):
            continue
        else:
            chunks.append(bytes(chunk))
    body = b"".join(chunks)
    headers = MutableHeaders(response.headers)
    if "content-length" in headers:
        del headers["content-length"]
    rebuilt = Response(
        content=body,
        status_code=response.status_code,
        headers=headers,
        background=response.background,
    )
    return rebuilt, decode_capped(body)


def _user_id_of(request: Request) -> int | None:
    value = getattr(request.state, "dav_user_id", None)
    return value if isinstance(value, int) and not isinstance(value, bool) else None


async def _try_write(
    factory: Any,
    *,
    user_id: int | None,
    method: str,
    path: str,
    depth: str | None,
    status_code: int,
    duration_ms: int,
    request_body: str,
    response_body: str,
    user_agent: str | None,
) -> None:
    if factory is None:
        return
    try:
        async with session_scope(factory) as session:
            await DavRequestLogService().record(
                session,
                user_id=user_id,
                method=method,
                path=path,
                depth=depth,
                status_code=status_code,
                duration_ms=duration_ms,
                request_body=request_body,
                response_body=response_body,
                user_agent=user_agent,
            )
    except Exception as exc:
        log.warning("meridian.dav.debug_log_write_failed", error=str(exc))


async def dav_logging_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """``dav.debug_log`` 为假时：一次缓存布尔判断后直接放行。

    为真时记录方法、路径、Depth、状态码、耗时、User-Agent 与截断后的请求/响应体。
    不存储 Authorization / Cookie / 任何未允许的头。

    无论开关，都会把 User-Agent 计入进程内聚合；失败不影响 DAV 响应。
    """
    try:
        return await _run_dav_logging(request, call_next)
    finally:
        try:
            record_hit(request.headers.get(_USER_AGENT_HEADER))
        except Exception as exc:
            log.warning("meridian.dav.client_stats_record_failed", error=str(exc))


async def _run_dav_logging(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    factory = getattr(request.app.state, "session_factory", None)
    snapshot = await load_live_snapshot(factory)
    if not snapshot.dav.debug_log:
        return await call_next(request)

    started = time.perf_counter()
    request_body = await _read_request_body(request, snapshot.dav.max_resource_size)
    depth = request.headers.get(_DEPTH_HEADER)
    user_agent = request.headers.get(_USER_AGENT_HEADER)
    method = request.method
    path = request.url.path
    try:
        response = await call_next(request)
    except Exception:
        await _try_write(
            factory,
            user_id=_user_id_of(request),
            method=method,
            path=path,
            depth=depth,
            status_code=500,
            duration_ms=_duration_ms(started),
            request_body=request_body,
            response_body="",
            user_agent=user_agent,
        )
        raise

    duration_ms = _duration_ms(started)
    try:
        response, response_body = await _materialize_response(response)
    except Exception as exc:
        log.warning("meridian.dav.debug_log_read_response_failed", error=str(exc))
        response_body = ""
    await _try_write(
        factory,
        user_id=_user_id_of(request),
        method=method,
        path=path,
        depth=depth,
        status_code=response.status_code,
        duration_ms=duration_ms,
        request_body=request_body,
        response_body=response_body,
        user_agent=user_agent,
    )
    return response
