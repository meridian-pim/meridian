"""设备同步协议。路由、用户数据投影与 SSE/ACK 生命周期由宿主管理。"""

from __future__ import annotations

from asyncio import wait_for
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable
from dataclasses import asdict
from datetime import timedelta
from hashlib import sha256
from json import dumps
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.api.deps import ApiPluginPrincipal, ApiSession, require_plugin_scope
from meridian.core.clock import get_clock
from meridian.core.errors import InvalidPayloadError, PermissionDeniedError
from meridian.core.live import subscribe, unsubscribe
from meridian.core.logging import get_logger
from meridian.core.settings_registry import SettingDescriptor, SettingType
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.plugin_api_tokens.service import PluginApiTokenService
from meridian.domain.plugin_settings.service import PluginSettingsService
from meridian.domain.reminders.registry import ReminderProviderContext
from meridian.plugins.context import PluginContext
from meridian.plugins.declarations import Declaration
from meridian.plugins.device_broker import ReminderBroker
from meridian.plugins.sdk import PluginHost, PluginOccurrenceView, PluginUserContext
from meridian.plugins.sync_items import (
    read_sync_item,
    registered_sync_items,
    registered_sync_items_for_user,
)
from meridian.plugins.worker import WorkerError

log = get_logger(__name__)
_SSE_WAIT_SECONDS = 15


class _ItemRequest(BaseModel):
    item_ids: list[str] = Field(min_length=1, max_length=128)


def _key(item_id: str) -> str:
    return "sync_item_" + sha256(item_id.encode()).hexdigest()[:24]


def _item_settings() -> tuple[SettingDescriptor, ...]:
    return tuple(
        SettingDescriptor(
            key=_key(item.id),
            type=SettingType.BOOL,
            default=False,
            description=f"同步自定义数据项：{item.name}",
            notes=item.description,
        )
        for item in registered_sync_items()
    )


def _visible(rows: list[PluginOccurrenceView]) -> list[dict[str, Any]]:
    return [asdict(row) for row in rows if row.overlay != "hide" and not row.overlay_hidden]


async def project(
    session: AsyncSession,
    runtime: RuntimeSettings,
    host: PluginHost,
    user: PluginUserContext,
    values: dict[str, Any],
    operation: str,
    tzid: str,
    item_ids: list[str],
) -> dict[str, Any]:
    """设备回调只能接收已启用的非敏感字段与本人可见数据。"""
    uid = user.user_id
    clock = get_clock()
    now = clock.now_in(tzid)
    data: dict[str, Any] = {
        "operation": operation,
        "tzid": tzid,
        "now": now.isoformat(),
        "settings": {
            k: values[k]
            for k in (
                "sync_agenda",
                "sync_tasks",
                "sync_important_dates",
                "sync_live_status",
                "agenda_calendar_ids",
                "agenda_days",
                "agenda_conflict_mode",
                "important_dates_days",
            )
        },
    }
    if operation == "config":
        return data
    if operation == "live-status":
        data["now"] = clock.now().isoformat()
        if values["sync_live_status"] is True:
            records = await host.time_records.list_running(session, uid)
            data["records"] = [
                {
                    "id": r.id,
                    "title": (r.description or "").strip()
                    or (r.linked_summary or "").strip()
                    or "未命名工时",
                    "started_at": r.started_at.isoformat(),
                    "target_ended_at": r.target_ended_at.isoformat() if r.target_ended_at else None,
                }
                for r in records
            ]
        return data
    if operation in ("items", "snapshots"):
        items = {
            v.id: v
            for v in await registered_sync_items_for_user(session, uid)
            if values.get(_key(v.id)) is True
        }
        if operation == "items":
            data["items"] = [
                {
                    "id": v.id,
                    "name": v.name,
                    "owner_plugin_id": v.owner_plugin_id,
                    "description": v.description,
                    "live_kinds": v.live_kinds,
                }
                for v in items.values()
            ]
        else:
            if set(item_ids) - items.keys():
                raise HTTPException(status_code=404, detail="同步数据项不存在或所属插件未启用")
            data["snapshots"] = []
            for key in dict.fromkeys(item_ids):
                try:
                    result = await read_sync_item(
                        key, session=session, user_id=uid, runtime=runtime
                    )
                    data["snapshots"].append({"id": key, "data": result})
                except Exception as exc:
                    log.warning(
                        "meridian.plugins.item_failed", item_id=key, error_type=type(exc).__name__
                    )
                    data["snapshots"].append(
                        {"id": key, "error": "读取失败，请查看 Meridian 服务端日志"}
                    )
        return data
    if operation != "snapshot":
        raise InvalidPayloadError("未知设备操作")
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    calendars = [
        c for c in await host.collections.list_for_user(session, uid) if c.type == "calendar"
    ]
    if values["sync_agenda"] is True and values["agenda_calendar_ids"]:
        data["events"] = _visible(
            await host.events.list_occurrence_views(
                session,
                uid,
                values["agenda_calendar_ids"],
                start,
                start + timedelta(days=values["agenda_days"]),
                default_tzid=tzid,
            )
        )[:100]
    if values["sync_tasks"] is True:
        ids = [c.id for c in calendars if "VTODO" in c.supported_components]
        if ids:
            data["tasks"] = _visible(
                await host.tasks.list_occurrences(
                    session,
                    ids,
                    now - timedelta(days=365),
                    start + timedelta(days=1),
                    default_tzid=tzid,
                    user_id=uid,
                    apply_overlay=True,
                    sort_by_default_preset=True,
                )
            )
    if values["sync_important_dates"] is True:
        highlights = next(
            (c for c in calendars if c.slug == runtime.collections.default_highlights_slug), None
        )
        if highlights:
            data["dates"] = _visible(
                await host.events.list_occurrence_views(
                    session,
                    uid,
                    [highlights.id],
                    start,
                    start + timedelta(days=values["important_dates_days"]),
                    default_tzid=tzid,
                )
            )[:100]
    return data


async def _sync_stream(
    user_id: int,
    is_active: Callable[[], Awaitable[bool]],
) -> AsyncIterator[str]:
    """把 Meridian 用户级数据变更作为 SSE 失效信号推送给客户端。"""
    queue = subscribe(user_id)
    try:
        if not await is_active():
            return
        yield 'event: sync\ndata: {"kinds":["connected"]}\n\n'
        while True:
            try:
                message = await wait_for(queue.get(), timeout=_SSE_WAIT_SECONDS)
            except TimeoutError:
                if not await is_active():
                    return
                yield ": keep-alive\n\n"
                continue
            if not message.kinds:
                continue
            if not await is_active():
                return
            payload = dumps({"kinds": list(message.kinds)}, ensure_ascii=False)
            yield f"event: sync\ndata: {payload}\n\n"
    finally:
        unsubscribe(user_id, queue)


async def _reminder_stream(
    user_id: int, broker: ReminderBroker, is_active: Callable[[], Awaitable[bool]]
) -> AsyncGenerator[str]:
    """持续输出当前用户的提醒事件；空闲时发送 SSE 注释心跳。"""
    while True:
        pending = await broker.next_for_user(
            user_id,
            wait_seconds=_SSE_WAIT_SECONDS,
        )
        if not await is_active():
            return
        if pending is None:
            yield ": keep-alive\n\n"
            continue
        payload = dumps(
            {
                "id": pending.notification_id,
                "type": pending.type_id,
                "title": pending.title,
                "body": pending.body,
                "tag": pending.tag,
            },
            ensure_ascii=False,
        )
        if not broker.claim(pending):
            continue
        yield f"id: {pending.notification_id}\nevent: reminder\ndata: {payload}\n\n"


def register_devices(ctx: PluginContext, item: Declaration) -> None:
    """登记只读同步路由和逐收件人隔离的提醒确认通道。"""
    from meridian.plugins.execution import execute

    router = APIRouter()
    plugin_id = ctx.info.id
    broker = ReminderBroker()

    async def authorized(session: AsyncSession, uid: int) -> bool:
        return await PluginSettingsService().is_user_authorized(session, plugin_id, uid)

    async def require(session: AsyncSession, uid: int) -> None:
        if not await authorized(session, uid):
            raise PermissionDeniedError("请先授权插件")

    async def stream(
        request: Request, session: ApiSession, principal: ApiPluginPrincipal, *, reminders: bool
    ) -> StreamingResponse:
        uid = principal.user_id
        await require(session, uid)
        await session.commit()

        async def active() -> bool:
            async with request.app.state.session_factory() as db:
                return await PluginApiTokenService().is_active(
                    db, token_id=principal.token_id, key_version=principal.key_version, user_id=uid
                ) and await authorized(db, uid)

        iterator = _reminder_stream(uid, broker, active) if reminders else _sync_stream(uid, active)
        return StreamingResponse(
            iterator,
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache, no-transform",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    if item.device_sync:
        ctx.register_api_permission(
            key="sync.read",
            title="读取同步数据",
            description="读取本人启用的快照、同步项目与变更信号。",
        )
        ctx.register_user_settings_factory(_item_settings)
        sync_scope = Depends(require_plugin_scope("sync.read"))

        async def query(
            request: Request,
            session: ApiSession,
            principal: ApiPluginPrincipal,
            operation: str,
            ids: list[str],
        ) -> dict[str, Any]:
            uid = principal.user_id
            user = PluginUserContext(plugin_id=plugin_id, user_id=uid)
            try:
                result = await execute(
                    session,
                    request.state.runtime,
                    ctx.info,
                    item,
                    user=user,
                    scope="user",
                    entry="device",
                    device=(operation, principal.default_tzid, ids),
                )
            except (WorkerError, TimeoutError, OSError, ValueError) as exc:
                raise InvalidPayloadError("设备请求未完成") from exc
            if not await PluginApiTokenService().is_active(
                session, token_id=principal.token_id, key_version=principal.key_version, user_id=uid
            ):
                raise PermissionDeniedError("设备授权已失效")
            return result

        def add_query(operation: str) -> None:
            @router.get("/sync/" + operation, dependencies=[sync_scope])
            async def get_data(
                request: Request, session: ApiSession, principal: ApiPluginPrincipal
            ) -> dict[str, Any]:
                return await query(request, session, principal, operation, [])

        for name in ("config", "snapshot", "items", "live-status"):
            add_query(name)

        @router.post("/sync/items/snapshots", dependencies=[sync_scope])
        async def snapshots(
            body: _ItemRequest, request: Request, session: ApiSession, principal: ApiPluginPrincipal
        ) -> dict[str, Any]:
            return await query(request, session, principal, "snapshots", body.item_ids)

        @router.get("/sync/stream", dependencies=[sync_scope])
        async def sync_stream(
            request: Request, session: ApiSession, principal: ApiPluginPrincipal
        ) -> StreamingResponse:
            return await stream(request, session, principal, reminders=False)

    provider = item.reminder
    if provider and provider.transport == "sse":
        ctx.register_api_permission(
            key="reminders.read", title="接收提醒", description="接收已渲染的用户提醒。"
        )
        ctx.register_api_permission(
            key="reminders.ack", title="确认提醒", description="确认本人设备已显示指定提醒。"
        )

        async def send(context: ReminderProviderContext) -> None:
            await require(context.session, context.user_id)
            msg = context.message
            await broker.deliver(
                user_id=context.user_id,
                notification_id=msg.id,
                type_id=msg.type,
                title=msg.title,
                body=msg.body,
                tag=msg.tag,
            )

        ctx.register_reminder_provider(
            provider.name, title=provider.title, description=provider.description, sender=send
        )

        @router.get(
            "/reminders/stream", dependencies=[Depends(require_plugin_scope("reminders.read"))]
        )
        async def reminder_stream(
            request: Request, session: ApiSession, principal: ApiPluginPrincipal
        ) -> StreamingResponse:
            return await stream(request, session, principal, reminders=True)

        @router.post(
            "/reminders/{notification_id}/ack",
            status_code=204,
            dependencies=[Depends(require_plugin_scope("reminders.ack"))],
        )
        async def ack(
            notification_id: str, session: ApiSession, principal: ApiPluginPrincipal
        ) -> Response:
            await require(session, principal.user_id)
            if not await broker.acknowledge(principal.user_id, notification_id):
                raise HTTPException(status_code=404, detail="提醒不存在、尚未发送或已过期")
            return Response(status_code=204)

    ctx.register_router(router)
