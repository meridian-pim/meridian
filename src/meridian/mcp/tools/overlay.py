"""覆盖层额外工具：仅覆盖后令牌且 ``mcp.overlay_tools_enabled`` 时出现在 list。"""

from __future__ import annotations

from typing import Any

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from meridian.core.errors import InvalidPayloadError, NotFoundError
from meridian.domain.collections.service import CollectionService
from meridian.domain.events.schemas import SplitResult
from meridian.domain.events.write import EventWriteService, overlay_put_result
from meridian.domain.overlay.service import OverlayService
from meridian.domain.resources.schemas import PutResult
from meridian.domain.tasks.write import TaskWriteService
from meridian.mcp.auth import overlay_tools_exposed
from meridian.mcp.context import (
    apply_overlay_view,
    calendar_visible,
    create_with_client_token,
    current_principal,
    current_runtime,
    load_calendar_target,
    mcp_session,
    mcp_write_meta,
)
from meridian.mcp.errors import wrap_domain
from meridian.mcp.serialize import as_recurrence_scope, overlay_row_summary, write_result_body
from meridian.mcp.tools.events import _event_fields, _event_patch, event_search_payload
from meridian.mcp.tools.todos import _partial_task_fields, _task_fields

_KINDS = frozenset({"patch", "hide", "add"})
_COMPONENTS = frozenset({"VEVENT", "VTODO"})


def _require_exposed(name: str) -> None:
    if overlay_tools_exposed(current_principal(), current_runtime()):
        return
    raise ToolError(f"Unknown tool: {name}")


def _normalize_component(component: str | None) -> str | None:
    if component is None or component.strip() == "":
        return None
    value = component.strip().upper()
    if value in {"EVENT", "VEVENT"}:
        return "VEVENT"
    if value in {"TASK", "TODO", "VTODO"}:
        return "VTODO"
    if value not in _COMPONENTS:
        raise InvalidPayloadError("非法 component，请用 VEVENT 或 VTODO", component=component)
    return value


def _normalize_kind(kind: str) -> str:
    value = kind.strip().casefold()
    if value not in _KINDS:
        raise InvalidPayloadError("非法 kind，请用 patch / hide / add", kind=kind)
    return value


async def _resolve_target(session: Any, id: str, component: str | None) -> Any:
    if component == "VTODO":
        return await load_calendar_target(session, "task", id)
    if component == "VEVENT":
        return await load_calendar_target(session, "event", id)
    try:
        return await load_calendar_target(session, "event", id)
    except NotFoundError:
        return await load_calendar_target(session, "task", id)


def register(server: MCPServer[Any]) -> None:
    @server.tool(
        name="overlay_status",
        description=(
            "查看某 UID / 集合上的覆盖层：kind / scope / patch / overlay_rev。"
            "传 id（数字或 uid:）或同时传 uid 与 collection_id。"
            "仅覆盖后令牌可用；原文令牌看不到本工具。"
        ),
    )
    async def overlay_status(
        id: str | None = None,
        uid: str | None = None,
        collection_id: int | None = None,
        component: str | None = None,
    ) -> dict[str, Any]:
        _require_exposed("overlay_status")
        principal = current_principal()
        try:
            component_type = _normalize_component(component)
            async with mcp_session() as session:
                resolved_uid = uid.strip() if uid is not None and uid.strip() else None
                resolved_collection = collection_id
                if id is not None and str(id).strip():
                    target = await _resolve_target(session, str(id).strip(), component_type)
                    resolved_uid = target.uid
                    resolved_collection = target.collection_id
                    component_type = target.component_type
                if resolved_uid is None or resolved_collection is None:
                    raise InvalidPayloadError("需要 id，或同时提供 uid 与 collection_id")
                collection = await CollectionService().get_owned(
                    session, principal.user_id, int(resolved_collection)
                )
                if not calendar_visible(collection):
                    raise NotFoundError("日历不存在")
                rows = await OverlayService().list_for_uid(
                    session, principal.user_id, int(resolved_collection), resolved_uid
                )
                return {
                    "uid": resolved_uid,
                    "collection_id": int(resolved_collection),
                    "component_type": component_type,
                    "items": [overlay_row_summary(row) for row in rows],
                }
        except Exception as exc:
            wrap_domain(exc)

    @server.tool(
        name="overlay_search_original",
        description=(
            "与 event_search 同一时间窗口与过滤参数，但不叠覆盖层。"
            "给覆盖后令牌偷看 raw，不必换原文令牌。"
            "参数含义同 event_search。"
        ),
    )
    async def overlay_search_original(
        query: str | None = None,
        start: str | None = None,
        end: str | None = None,
        calendars: list[int] | None = None,
        tags_any: list[str] | None = None,
        tags_all: list[str] | None = None,
        status: str | None = None,
        source: str | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        _require_exposed("overlay_search_original")
        try:
            return await event_search_payload(
                query=query,
                start=start,
                end=end,
                calendars=calendars,
                tags_any=tags_any,
                tags_all=tags_all,
                status=status,
                source=source,
                limit=limit,
                apply_overlay=False,
                include_overlay=False,
            )
        except Exception as exc:
            wrap_domain(exc)

    @server.tool(
        name="overlay_upsert",
        description=(
            "对只读日历写覆盖层。kind=patch 改字段、hide 隐藏、add 新增。"
            "patch / hide 需要 id（数字或 uid:）。add 需要 calendar_id、summary、dtstart。"
            "scope：all（默认）/ this / this_and_future；后两者要 recurrence_id。"
            "component 可指定 VEVENT / VTODO；省略则按 id 推断，add 默认 VEVENT。"
            "client_token：可选幂等键，scope=overlay_upsert；overlay-add 无 dav 行时忽略。"
            "这是写工具，受 mcp.write_enabled 约束。"
        ),
    )
    async def overlay_upsert(
        kind: str,
        id: str | None = None,
        calendar_id: int | None = None,
        component: str | None = None,
        summary: str | None = None,
        dtstart: str | None = None,
        dtend: str | None = None,
        due: str | None = None,
        time_type: str | None = None,
        tzid: str | None = None,
        description: str | None = None,
        location: str | None = None,
        status: str | None = None,
        classification: str | None = None,
        rrule: str | None = None,
        categories: list[str] | None = None,
        percent_complete: int | None = None,
        completed: str | None = None,
        priority: int | None = None,
        scope: str = "all",
        recurrence_id: str | None = None,
        if_match: str | None = None,
        client_token: str | None = None,
    ) -> dict[str, Any]:
        _require_exposed("overlay_upsert")
        if not apply_overlay_view():
            raise ToolError("Unknown tool: overlay_upsert")
        principal = current_principal()
        runtime = current_runtime()
        try:
            action = _normalize_kind(kind)
            component_type = _normalize_component(component)
            async with mcp_session() as session:
                if action == "add":
                    return await _upsert_add(
                        session,
                        principal,
                        runtime,
                        calendar_id=calendar_id,
                        component_type=component_type,
                        summary=summary,
                        dtstart=dtstart,
                        dtend=dtend,
                        due=due,
                        time_type=time_type,
                        tzid=tzid,
                        description=description,
                        location=location,
                        status=status,
                        classification=classification,
                        rrule=rrule,
                        categories=categories,
                        percent_complete=percent_complete,
                        priority=priority,
                        client_token=client_token,
                    )
                if id is None or not str(id).strip():
                    raise InvalidPayloadError("patch / hide 需要 id")
                target = await _resolve_target(session, str(id).strip(), component_type)
                if target.is_local:
                    raise InvalidPayloadError(
                        "overlay_upsert 只用于只读日历，本地日历请用 event_update / todo_update"
                    )
                bind_id = 0 if target.resource is None else int(target.resource.id)
                write_ref: int | str = (
                    target.public_id if target.resource is None else target.resource.id
                )

                async def _mutate() -> PutResult:
                    return await _upsert_existing(
                        session,
                        principal,
                        runtime,
                        target.component_type,
                        write_ref,
                        action=action,
                        summary=summary,
                        dtstart=dtstart,
                        dtend=dtend,
                        due=due,
                        time_type=time_type,
                        tzid=tzid,
                        description=description,
                        location=location,
                        status=status,
                        classification=classification,
                        rrule=rrule,
                        categories=categories,
                        percent_complete=percent_complete,
                        completed=completed,
                        priority=priority,
                        scope=scope,
                        recurrence_id=recurrence_id,
                        if_match=if_match,
                    )

                result, replayed = await create_with_client_token(
                    session,
                    scope="overlay_upsert",
                    client_token=client_token,
                    factory=_mutate,
                    bind_resource=bind_id > 0,
                )
                body = write_result_body(result, target.collection_id, resource_id=target.public_id)
                body["replayed"] = replayed
                body["kind"] = action
                return body
        except Exception as exc:
            wrap_domain(exc)

    @server.tool(
        name="overlay_clear",
        description=(
            "清除该 UID 上的全部覆盖层（含取消隐藏与 overlay-add）。"
            "id 为数字或 uid:。client_token 可选幂等，scope=overlay_clear。"
            "这是写工具，受 mcp.write_enabled 约束。"
        ),
    )
    async def overlay_clear(id: str, client_token: str | None = None) -> dict[str, Any]:
        _require_exposed("overlay_clear")
        if not apply_overlay_view():
            raise ToolError("Unknown tool: overlay_clear")
        principal = current_principal()
        runtime = current_runtime()
        try:
            async with mcp_session() as session:
                target = await _resolve_target(session, id, None)
                if target.is_local:
                    raise InvalidPayloadError("overlay_clear 只用于只读日历上的覆盖层")
                bind_id = 0 if target.resource is None else int(target.resource.id)
                writer: EventWriteService | TaskWriteService
                if target.component_type == "VTODO":
                    writer = TaskWriteService(runtime)
                else:
                    writer = EventWriteService(runtime)
                write_ref: int | str = (
                    target.public_id if target.resource is None else target.resource.id
                )

                async def _clear() -> PutResult:
                    await writer.clear_overlay(
                        session, principal.user_id, write_ref, mcp_write_meta()
                    )
                    return overlay_put_result(
                        uid=target.uid,
                        overlay_rev=0,
                        component_type=target.component_type,
                        created=False,
                        resource_id=bind_id,
                        href=f"uid:{target.uid}"
                        if target.resource is None
                        else target.resource.href,
                    )

                result, replayed = await create_with_client_token(
                    session,
                    scope="overlay_clear",
                    client_token=client_token,
                    factory=_clear,
                    bind_resource=bind_id > 0,
                )
                body = {
                    "cleared": True,
                    "uid": target.uid,
                    "collection_id": target.collection_id,
                    "replayed": replayed,
                }
                if isinstance(result, PutResult):
                    body["id"] = result.href if result.resource_id <= 0 else result.resource_id
                else:
                    body["id"] = result
                return body
        except Exception as exc:
            wrap_domain(exc)


async def _upsert_add(
    session: Any,
    principal: Any,
    runtime: Any,
    *,
    calendar_id: int | None,
    component_type: str | None,
    summary: str | None,
    dtstart: str | None,
    dtend: str | None,
    due: str | None,
    time_type: str | None,
    tzid: str | None,
    description: str | None,
    location: str | None,
    status: str | None,
    classification: str | None,
    rrule: str | None,
    categories: list[str] | None,
    percent_complete: int | None,
    priority: int | None,
    client_token: str | None,
) -> dict[str, Any]:
    if calendar_id is None:
        raise InvalidPayloadError("add 需要 calendar_id")
    if summary is None or not summary.strip():
        raise InvalidPayloadError("add 需要 summary")
    if dtstart is None or not dtstart.strip():
        raise InvalidPayloadError("add 需要 dtstart")
    kind = component_type or "VEVENT"
    collection = await CollectionService().get_owned(session, principal.user_id, calendar_id)
    if not calendar_visible(collection):
        raise NotFoundError("日历不存在")
    if collection.is_writable:
        raise InvalidPayloadError("overlay_upsert add 只用于只读日历，本地日历请用 event_create")
    if kind == "VTODO":
        fields = _task_fields(
            summary=summary,
            due=due,
            dtstart=dtstart,
            time_type=time_type,
            tzid=tzid,
            default_tzid=principal.tzid,
            description=description,
            location=location,
            status=status,
            classification=classification,
            rrule=rrule,
            categories=categories,
            percent_complete=percent_complete,
            priority=priority,
        )

        async def _create_todo() -> PutResult:
            return await TaskWriteService(runtime).create(
                session, principal.user_id, calendar_id, fields, mcp_write_meta()
            )

        factory = _create_todo
    else:
        event_fields = _event_fields(
            summary=summary,
            dtstart=dtstart,
            tzid=tzid or principal.tzid,
            time_type=time_type,
            dtend=dtend,
            description=description,
            location=location,
            status=status,
            classification=classification,
            rrule=rrule,
            categories=categories,
        )

        async def _create_event() -> PutResult:
            return await EventWriteService(runtime).create(
                session, principal.user_id, calendar_id, event_fields, mcp_write_meta()
            )

        factory = _create_event
    result, replayed = await create_with_client_token(
        session,
        scope="overlay_upsert",
        client_token=client_token,
        factory=factory,
        bind_resource=bool(collection.is_writable),
    )
    body = write_result_body(result, calendar_id)
    body["replayed"] = replayed
    body["kind"] = "add"
    return body


async def _upsert_existing(
    session: Any,
    principal: Any,
    runtime: Any,
    component_type: str,
    write_ref: int | str,
    *,
    action: str,
    summary: str | None,
    dtstart: str | None,
    dtend: str | None,
    due: str | None,
    time_type: str | None,
    tzid: str | None,
    description: str | None,
    location: str | None,
    status: str | None,
    classification: str | None,
    rrule: str | None,
    categories: list[str] | None,
    percent_complete: int | None,
    completed: str | None,
    priority: int | None,
    scope: str,
    recurrence_id: str | None,
    if_match: str | None,
) -> PutResult:
    meta = mcp_write_meta(if_match=if_match or None)
    rec_scope = as_recurrence_scope(scope)
    if action == "hide":
        if component_type == "VTODO":
            result = await TaskWriteService(runtime).delete(
                session,
                principal.user_id,
                write_ref,
                meta,
                scope=rec_scope,
                recurrence_id=recurrence_id,
            )
        else:
            result = await EventWriteService(runtime).delete(
                session,
                principal.user_id,
                write_ref,
                meta,
                scope=rec_scope,
                recurrence_id=recurrence_id,
            )
        if isinstance(result, int):
            raise InvalidPayloadError("hide 应写覆盖层，不能软删本地资源")
        return result
    if component_type == "VTODO":
        fields = _partial_task_fields(
            summary=summary,
            due=due,
            dtstart=dtstart,
            time_type=time_type,
            tzid=tzid,
            default_tzid=principal.tzid,
            description=description,
            location=location,
            status=status,
            classification=classification,
            rrule=rrule,
            categories=categories,
            percent_complete=percent_complete,
            completed=completed,
            priority=priority,
        )
        updated = await TaskWriteService(runtime).update(
            session,
            principal.user_id,
            write_ref,
            fields,
            meta,
            scope=rec_scope,
            recurrence_id=recurrence_id,
        )
    else:
        fields_event = _event_patch(
            tzid_context=principal.tzid,
            summary=summary,
            dtstart=dtstart,
            time_type=time_type,
            dtend=dtend,
            tzid=tzid,
            description=description,
            location=location,
            status=status,
            classification=classification,
            rrule=rrule,
            categories=categories,
        )
        updated = await EventWriteService(runtime).update(
            session,
            principal.user_id,
            write_ref,
            fields_event,
            meta,
            scope=rec_scope,
            recurrence_id=recurrence_id,
        )
    if isinstance(updated, int):
        raise InvalidPayloadError("patch 应写覆盖层")
    if isinstance(updated, SplitResult):
        return updated.original
    return updated
