"""MCP 请求级 principal、session 与 WriteMeta。

L1 适配层：不 import ``meridian.db`` / ``sqlalchemy``。session factory 挂在
宿主 FastAPI ``app.state`` 上，由 ``bind_host_app`` 在挂载时注入。
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from contextvars import ContextVar, Token
from dataclasses import dataclass
from typing import Any

from meridian.api.ids import parse_resource_ref
from meridian.core.errors import NotFoundError
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.app_settings.service import load_live_snapshot
from meridian.domain.collections.service import CollectionService
from meridian.domain.idempotency.service import IdempotencyService
from meridian.domain.overlay.resolve import CalendarTarget, resolve_calendar_target
from meridian.domain.resources.schemas import PutResult, WriteMeta
from meridian.domain.resources.service import ResourceService, run_after_commit_hooks

SessionFactory = Any
HostApp = Any

_KIND_TO_COMPONENT = {
    "event": "VEVENT",
    "task": "VTODO",
    "contact": "VCARD",
}

_host_app: HostApp | None = None


@dataclass(frozen=True, slots=True)
class McpPrincipal:
    user_id: int
    token_id: int
    username: str
    tzid: str
    week_start: int
    label: str
    client_ip: str | None
    user_agent: str | None
    show_original: bool
    contacts: bool = False
    scopes: frozenset[str] = frozenset()
    search_kinds: frozenset[str] = frozenset()
    managed: frozenset[tuple[str, str]] = frozenset()
    writes: bool = False
    recheck: Callable[[Any], Awaitable[None]] | None = None


_principal: ContextVar[McpPrincipal | None] = ContextVar("mcp_principal", default=None)
_runtime: ContextVar[RuntimeSettings | None] = ContextVar("mcp_runtime", default=None)


def bind_host_app(app: HostApp) -> None:
    """挂载时记下宿主 FastAPI 应用，供请求期取 session_factory。"""
    global _host_app
    _host_app = app


def get_host_app() -> HostApp:
    if _host_app is None:
        msg = "MCP 尚未挂载"
        raise RuntimeError(msg)
    return _host_app


def get_session_factory() -> SessionFactory:
    return get_host_app().state.session_factory


def current_principal() -> McpPrincipal:
    principal = _principal.get()
    if principal is None:
        msg = "未认证 [authentication_failed]"
        raise RuntimeError(msg)
    return principal


def current_runtime() -> RuntimeSettings:
    runtime = _runtime.get()
    if runtime is not None:
        return runtime
    raise RuntimeError("MCP runtime 未绑定")


def set_request_context(
    principal: McpPrincipal, runtime: RuntimeSettings
) -> tuple[Token[McpPrincipal | None], Token[RuntimeSettings | None]]:
    return _principal.set(principal), _runtime.set(runtime)


def reset_request_context(
    principal_token: Token[McpPrincipal | None],
    runtime_token: Token[RuntimeSettings | None],
) -> None:
    _principal.reset(principal_token)
    _runtime.reset(runtime_token)


@asynccontextmanager
async def mcp_session() -> AsyncIterator[Any]:
    """一次工具调用 = 一个 session = 一个事务。成功则 commit，再跑 after-commit hook。"""
    factory = get_session_factory()
    async with factory() as session:
        try:
            yield session
            check = current_principal().recheck
            if check:
                await check(session)
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        await run_after_commit_hooks(session)


def apply_overlay_view() -> bool:
    """覆盖后令牌叠 sidecar；原文令牌主工具不叠。"""
    return not current_principal().show_original


def mcp_write_meta(*, if_match: str | None = None) -> WriteMeta:
    principal = current_principal()
    client_info = principal.user_agent or principal.label
    return WriteMeta(
        actor_type="agent",
        actor_id=principal.user_id,
        source="mcp",
        client_info=client_info[:512] if client_info else None,
        if_match=if_match,
        overlay_writes=not principal.show_original,
    )


async def load_live_runtime() -> RuntimeSettings:
    return await load_live_snapshot(get_session_factory())


def calendar_visible(collection: Any) -> bool:
    """生成日历含联系人的生日和纪念日，所有查询和覆盖写入均需联系人读取权限。"""
    return collection.source_type != "generated" or current_principal().contacts


async def load_owned_resource(
    session: Any,
    kind: str,
    ref: str | int,
    *,
    include_deleted: bool = False,
) -> Any:
    """按数字 id 或 ``uid:`` 前缀加载当前用户的资源；类型不符当不存在。"""
    expected = _KIND_TO_COMPONENT.get(kind)
    if expected is None:
        raise NotFoundError("资源不存在", type=kind)
    principal = current_principal()
    resources = ResourceService(current_runtime())
    ref_kind, value = parse_resource_ref(str(ref))
    if ref_kind == "uid":
        resource = await resources.get_owned_by_uid(
            session, principal.user_id, str(value), include_deleted=include_deleted
        )
    else:
        resource = await resources.get_owned(
            session, principal.user_id, int(value), include_deleted=include_deleted
        )
    if resource.component_type != expected:
        raise NotFoundError("资源不存在", type=kind, resource_id=resource.id)
    if kind == "event" and not principal.contacts:
        collection = await CollectionService().get_owned(
            session, principal.user_id, resource.collection_id, include_deleted=include_deleted
        )
        if not calendar_visible(collection):
            raise NotFoundError("资源不存在")
    return resource


async def load_calendar_target(session: Any, kind: str, ref: str | int) -> CalendarTarget:
    """覆盖后视图：已有资源或 overlay-add。原文视图请用 ``load_owned_resource``。"""
    expected = _KIND_TO_COMPONENT.get(kind)
    if expected is None:
        raise NotFoundError("资源不存在", type=kind)
    principal = current_principal()
    target = await resolve_calendar_target(
        session,
        principal.user_id,
        ref,
        expected,
        resources=ResourceService(current_runtime()),
    )
    if not calendar_visible(target.collection):
        raise NotFoundError("资源不存在")
    return target


async def create_with_client_token(
    session: Any,
    *,
    scope: str,
    client_token: str | None,
    factory: Callable[[], Awaitable[PutResult]],
    bind_resource: bool = True,
) -> tuple[PutResult | int, bool]:
    """可选 ``client_token`` 的创建。

    返回 ``(PutResult | 已有 resource_id, replayed)``。replayed=True 时第一项是 int。
    失败时随调用方 session 回滚，认领行一并撤销。
    ``bind_resource=False`` 用于 overlay-add（没有 ``dav_resources`` 行可绑）。
    """
    if client_token is None or client_token == "" or not bind_resource:
        result = await factory()
        return result, False
    principal = current_principal()
    idem = IdempotencyService()
    existing = await idem.claim(
        session, user_id=principal.user_id, scope=scope, client_token=client_token
    )
    if existing is not None:
        return existing, True
    result = await factory()
    await idem.bind(
        session,
        user_id=principal.user_id,
        scope=scope,
        client_token=client_token,
        resource_id=result.resource_id,
    )
    return result, False
