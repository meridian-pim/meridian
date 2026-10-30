"""Todo 工具：搜索、读写、完成、恢复与历史。"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta
from typing import Any

from mcp.server import MCPServer

from meridian.api.schemas.events import AlarmIn
from meridian.core.clock import get_clock
from meridian.core.errors import InvalidPayloadError, NotFoundError
from meridian.domain.collections.service import CollectionService
from meridian.domain.events.service import EventService
from meridian.domain.history.service import HistoryService
from meridian.domain.resources.schemas import PutResult
from meridian.domain.resources.service import ResourceService
from meridian.domain.search.service import SearchService
from meridian.domain.tags.schemas import normalize_tag_name
from meridian.domain.tags.service import TagService
from meridian.domain.tasks.schemas import PartialTaskFields, TaskFields
from meridian.domain.tasks.service import TaskService
from meridian.domain.tasks.write import TaskWriteService
from meridian.domain.trash.service import TrashService
from meridian.formats.ical.alarms import parse_alarm_specs
from meridian.formats.ical.parse import parse as parse_ical
from meridian.mcp.context import (
    apply_overlay_view,
    create_with_client_token,
    current_principal,
    current_runtime,
    load_calendar_target,
    load_owned_resource,
    mcp_session,
    mcp_write_meta,
)
from meridian.mcp.errors import wrap_domain
from meridian.mcp.limits import clamp_limit
from meridian.mcp.serialize import (
    as_recurrence_scope,
    event_or_task_body,
    history_summary,
    occurrence_summary,
    overlay_add_body,
    search_hit_summary,
    write_result_body,
)
from meridian.mcp.timeparse import (
    infer_time_type,
    midnight_on,
    parse_create_temporal,
    parse_optional_range,
)

_VTODO = "VTODO"
_VIEWS = frozenset({"today", "upcoming", "overdue"})


def register(server: MCPServer[Any]) -> None:
    @server.tool(
        name="todo_search",
        description=(
            "搜索或列出待办。查「今天的待办 / 接下来要做什么 / 过期了哪些」用 view 预设；"
            "按关键词、标签搜用 query（无日期的待办只能靠 query 找到）。"
            "view：Today=今天当地日；Upcoming=现在起 90 天且排除 COMPLETED；"
            "Overdue=过去 365 天到现在、排除 COMPLETED，且实例结束时间已过（零时长用开始时间）。"
            "大小写不敏感。省略 view 且有 query 走关键词搜索；都空则等同 Upcoming。"
            "start/end 接受 ISO 8601 或 today / tomorrow / this week / next N days，可覆盖预设窗口。"
            "calendars 为日历数字 id；省略则查所有支持 VTODO 的日历。"
            "tags_any 任一命中、tags_all 必须都有。status 按 iCalendar STATUS 过滤。"
            "limit 未传用默认条数，超过上限会钳制。返回 {items: [...]} 摘要，不含 raw。"
            "覆盖后令牌叠覆盖层；原文令牌看到 raw。"
        ),
    )
    async def todo_search(
        query: str | None = None,
        view: str | None = None,
        start: str | None = None,
        end: str | None = None,
        calendars: list[int] | None = None,
        tags_any: list[str] | None = None,
        tags_all: list[str] | None = None,
        status: str | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        principal = current_principal()
        runtime = current_runtime()
        try:
            view_key = _normalize_view(view)
            keyword = _blank_to_none(query)
            start_at, end_at = parse_optional_range(
                start, end, principal.tzid, week_start=principal.week_start
            )
            cap = clamp_limit(limit, runtime)
            async with mcp_session() as session:
                if view_key is None and keyword is not None:
                    return await _keyword_search(
                        session,
                        principal.user_id,
                        principal.tzid,
                        query=keyword,
                        start_at=start_at,
                        end_at=end_at,
                        calendars=calendars,
                        tags_any=tags_any,
                        tags_all=tags_all,
                        status=status,
                        limit=cap,
                    )
                window_start, window_end, overdue, exclude = _agenda_window(
                    view_key,
                    start_at,
                    end_at,
                    principal.tzid,
                    past_window_days=runtime.occurrence.past_window_days,
                )
                collection_ids = await _resolve_vtodo_calendar_ids(
                    session,
                    principal.user_id,
                    calendars,
                )
                if not collection_ids:
                    return {"items": []}
                overlay = apply_overlay_view()
                occurrences = await TaskService(EventService(runtime)).list_occurrences(
                    session,
                    collection_ids,
                    window_start,
                    window_end,
                    default_tzid=principal.tzid,
                    include_undated=view_key == "today",
                    user_id=principal.user_id,
                    apply_overlay=overlay,
                )
                if view_key == "today":
                    today_start, today_end = _today_window(principal.tzid)
                    occurrences = [
                        row
                        for row in occurrences
                        if _keep_today_occurrence(row, today_start=today_start, today_end=today_end)
                    ]
                items = await _agenda_items(
                    session,
                    principal.tzid,
                    occurrences,
                    tags_any=tags_any,
                    tags_all=tags_all,
                    status=status,
                    exclude_statuses=exclude,
                    needle=keyword,
                    overdue_now=get_clock().now() if overdue else None,
                    limit=cap,
                    include_overlay=overlay,
                )
                return {"items": items}
        except Exception as exc:
            wrap_domain(exc)

    @server.tool(
        name="todo_get",
        description=(
            "按 id 读取一条待办的主组件。id 可以是数字资源 id，或 uid: 前缀的 UID。"
            "默认摘要（标题、状态、due、标签等）。detail=true 才给 description、"
            "location、categories、rrule、completed 与受支持 DISPLAY alarms。不要用本工具列很多条，请用 todo_search。"
            "覆盖后令牌详情已叠覆盖层；原文令牌返回 raw。"
        ),
    )
    async def todo_get(id: str, detail: bool = False) -> dict[str, Any]:
        try:
            async with mcp_session() as session:
                return await _todo_detail_body(session, id, detail=detail)
        except Exception as exc:
            wrap_domain(exc)

    @server.tool(
        name="todo_create",
        description=(
            "新建一条待办。summary 必填。due / dtstart 用 ISO 8601 或 today / tomorrow / "
            "this week / next N days；纯日期 YYYY-MM-DD 表示全天。省略 time_type 时按 due/dtstart 推断。"
            "省略 tzid 用当前用户默认时区。省略 calendar_id 时写入第一个 writable 且支持 VTODO 的日历；"
            "覆盖后令牌可把只读日历当覆盖层新增目标；原文令牌指定只读日历会失败。"
            "client_token 可选：同一用户同一 token 重试返回原先那条，replayed=true，不会重复创建。"
            "categories 为标签名。detail=true 时返回详情字段。返回待办正文 + replayed。"
            "alarms 可选：支持的 DISPLAY 提醒数组；relative 使用有符号 offset_minutes 与 related START/END，absolute 使用带时区 ISO 8601 at。其它复杂 VALARM 保留不触发。"
        ),
    )
    async def todo_create(
        summary: str,
        due: str | None = None,
        dtstart: str | None = None,
        calendar_id: int | None = None,
        time_type: str | None = None,
        tzid: str | None = None,
        description: str | None = None,
        location: str | None = None,
        status: str | None = None,
        classification: str | None = None,
        rrule: str | None = None,
        categories: list[str] | None = None,
        percent_complete: int | None = None,
        priority: int | None = None,
        alarms: list[AlarmIn] | None = None,
        client_token: str | None = None,
        detail: bool = False,
    ) -> dict[str, Any]:
        principal = current_principal()
        runtime = current_runtime()
        try:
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
                alarms=alarms,
            )
            async with mcp_session() as session:
                if calendar_id is None:
                    target = await _first_writable_vtodo(
                        session, principal.user_id, overlay_view=apply_overlay_view()
                    )
                else:
                    target = await _require_vtodo_calendar(session, principal.user_id, calendar_id)
                resolved_calendar_id = int(target.id)

                async def _create() -> PutResult:
                    return await TaskWriteService(runtime).create(
                        session,
                        principal.user_id,
                        resolved_calendar_id,
                        fields,
                        mcp_write_meta(),
                    )

                result, replayed = await create_with_client_token(
                    session,
                    scope="todo_create",
                    client_token=client_token,
                    factory=_create,
                    bind_resource=bool(target.is_writable),
                )
                if isinstance(result, PutResult) and int(result.resource_id) <= 0:
                    body = write_result_body(result, resolved_calendar_id)
                    body["replayed"] = replayed
                    return body
                resource_id = result if isinstance(result, int) else result.resource_id
                body = await _todo_detail_body(session, resource_id, detail=detail)
                body["replayed"] = replayed
                return body
        except Exception as exc:
            wrap_domain(exc)

    @server.tool(
        name="todo_update",
        description=(
            "部分更新待办。只传要改的字段，未传的保持原值。"
            "due / dtstart 规则同 todo_create。重复待办用 scope=this / this_and_future / all"
            "（默认 all）；this 与 this_and_future 必须带 recurrence_id（来自 todo_search 实例）。"
            "if_match 为 etag，用于避免覆盖他人刚写的版本。"
            "改完成状态请用 todo_complete，不要只 PATCH status。"
            "alarms 传入时整体替换受支持 DISPLAY 子集；复杂 VALARM 原样保留。"
        ),
    )
    async def todo_update(
        id: str,
        summary: str | None = None,
        due: str | None = None,
        dtstart: str | None = None,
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
        alarms: list[AlarmIn] | None = None,
        scope: str = "all",
        recurrence_id: str | None = None,
        if_match: str | None = None,
        detail: bool = False,
    ) -> dict[str, Any]:
        principal = current_principal()
        runtime = current_runtime()
        try:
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
                alarms=alarms,
            )
            async with mcp_session() as session:
                write_ref, collection_id, public_id = await _todo_write_ref(session, id)
                result = await TaskWriteService(runtime).update(
                    session,
                    principal.user_id,
                    write_ref,
                    fields,
                    mcp_write_meta(if_match=if_match),
                    scope=as_recurrence_scope(scope),
                    recurrence_id=recurrence_id,
                )
                body = write_result_body(result, collection_id, resource_id=public_id)
                if detail:
                    body["task"] = await _todo_detail_body(session, public_id, detail=True)
                return body
        except Exception as exc:
            wrap_domain(exc)

    @server.tool(
        name="todo_complete",
        description=(
            "把待办标为完成：STATUS=COMPLETED、PERCENT-COMPLETE=100、写入 COMPLETED 时间戳。"
            "这是专用完成工具，不要用 todo_update 改 status 来代替。"
            "重复待办：scope 默认 all（整条系列）；this / this_and_future 需 recurrence_id。"
            "if_match 可选 etag。"
        ),
    )
    async def todo_complete(
        id: str,
        scope: str = "all",
        recurrence_id: str | None = None,
        if_match: str | None = None,
    ) -> dict[str, Any]:
        principal = current_principal()
        runtime = current_runtime()
        try:
            async with mcp_session() as session:
                write_ref, collection_id, public_id = await _todo_write_ref(session, id)
                result = await TaskWriteService(runtime).complete(
                    session,
                    principal.user_id,
                    write_ref,
                    mcp_write_meta(if_match=if_match),
                    scope=as_recurrence_scope(scope),
                    recurrence_id=recurrence_id,
                )
                return write_result_body(result, collection_id, resource_id=public_id)
        except Exception as exc:
            wrap_domain(exc)

    @server.tool(
        name="todo_delete",
        description=(
            "删除待办。默认 scope=all 整条软删进回收站，可用 todo_restore 找回。"
            "重复待办：this 排除单次实例，this_and_future 截断从该次起的将来；"
            "这两种必须带 recurrence_id。if_match 可选 etag。"
        ),
    )
    async def todo_delete(
        id: str,
        scope: str = "all",
        recurrence_id: str | None = None,
        if_match: str | None = None,
    ) -> dict[str, Any]:
        principal = current_principal()
        runtime = current_runtime()
        try:
            async with mcp_session() as session:
                write_ref, collection_id, public_id = await _todo_write_ref(session, id)
                result = await TaskWriteService(runtime).delete(
                    session,
                    principal.user_id,
                    write_ref,
                    mcp_write_meta(if_match=if_match),
                    scope=as_recurrence_scope(scope),
                    recurrence_id=recurrence_id,
                )
                return write_result_body(result, collection_id, resource_id=public_id)
        except Exception as exc:
            wrap_domain(exc)

    @server.tool(
        name="todo_restore",
        description=(
            "恢复待办。不传 version_no：从回收站恢复最近软删的内容。"
            "传 version_no：回滚到该历史版本（已删或未删都可以）。"
            "id 可以是数字 id 或 uid: 前缀。先用 todo_history 看 version_no。"
        ),
    )
    async def todo_restore(id: str, version_no: int | None = None) -> dict[str, Any]:
        principal = current_principal()
        runtime = current_runtime()
        try:
            async with mcp_session() as session:
                resource = await load_owned_resource(session, "task", id, include_deleted=True)
                meta = mcp_write_meta()
                if version_no is not None:
                    result = await ResourceService(runtime).restore(
                        session,
                        resource_id=resource.id,
                        version_no=version_no,
                        meta=meta,
                    )
                else:
                    result = await TrashService(runtime).restore(
                        session, principal.user_id, resource.id, meta
                    )
                return write_result_body(result, resource.collection_id, resource_id=resource.id)
        except Exception as exc:
            wrap_domain(exc)

    @server.tool(
        name="todo_history",
        description=(
            "列出一条待办的版本历史（含已进回收站的）。"
            "默认每条只有 version_no、change_type、actor、source、时间；"
            "detail=true 才附带该版本 raw iCalendar。Agent 上下文很贵，不要默认开 detail。"
            "若要回滚，把 version_no 交给 todo_restore。"
        ),
    )
    async def todo_history(id: str, detail: bool = False) -> dict[str, Any]:
        principal = current_principal()
        try:
            async with mcp_session() as session:
                resource = await load_owned_resource(session, "task", id, include_deleted=True)
                versions = await HistoryService().list_for_user(
                    session, principal.user_id, resource.id
                )
                items: list[dict[str, Any]] = []
                for row in versions:
                    item = history_summary(row)
                    if detail:
                        item["raw_data"] = row.raw_data
                    items.append(item)
                return {"id": resource.id, "versions": items}
        except Exception as exc:
            wrap_domain(exc)


def _blank_to_none(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _todo_resource_id(row: Any) -> int | None:
    rid = getattr(row, "resource_id", None)
    if rid is None:
        return None
    return int(rid)


async def _todo_detail_body(session: Any, id: str | int, *, detail: bool) -> dict[str, Any]:
    principal = current_principal()
    overlay = apply_overlay_view()
    if overlay:
        target = await load_calendar_target(session, "task", id)
        if target.resource is None:
            return await overlay_add_body(
                session, target, principal.tzid, detail=detail, user_id=principal.user_id
            )
        resource = target.resource
    else:
        resource = await load_owned_resource(session, "task", id)
    return await event_or_task_body(
        session,
        resource,
        principal.tzid,
        detail=detail,
        apply_overlay=overlay,
        user_id=principal.user_id,
    )


async def _todo_write_ref(session: Any, id: str) -> tuple[int | str, int, int | str]:
    if apply_overlay_view():
        target = await load_calendar_target(session, "task", id)
        public = target.public_id
        write_ref: int | str = public if target.resource is None else target.resource.id
        return write_ref, target.collection_id, public
    resource = await load_owned_resource(session, "task", id)
    return resource.id, resource.collection_id, resource.id


def _normalize_view(view: str | None) -> str | None:
    token = _blank_to_none(view)
    if token is None:
        return None
    key = token.casefold()
    if key not in _VIEWS:
        raise InvalidPayloadError("非法 view，请用 Today / Upcoming / Overdue", view=view)
    return key


def _today_window(tzid: str) -> tuple[datetime, datetime]:
    start = midnight_on(get_clock().today_in(tzid), tzid)
    return start, start + timedelta(days=1)


def _keep_today_occurrence(row: Any, *, today_start: datetime, today_end: datetime) -> bool:
    status = str(getattr(row, "status", None) or "").upper()
    if status == "CANCELLED":
        return False
    percent = getattr(row, "percent_complete", None)
    completed = status == "COMPLETED" or percent == 100
    start = getattr(row, "instance_start", None)
    end = getattr(row, "instance_end", None)
    if start is None and end is None:
        return not completed
    inst_start = start if start is not None else today_start
    inst_end = end if end is not None else inst_start
    if inst_start == inst_end:
        in_today = today_start <= inst_start < today_end
    else:
        in_today = inst_start < today_end and inst_end > today_start
    if in_today:
        return True
    marker = start if start is not None and end is not None and start == end else end or start
    if marker is not None and marker < today_start:
        return not completed
    return False


def _agenda_window(
    view_key: str | None,
    start_at: datetime | None,
    end_at: datetime | None,
    tzid: str,
    *,
    past_window_days: int,
) -> tuple[datetime, datetime, bool, frozenset[str] | None]:
    now = get_clock().now()
    overdue = False
    exclude: frozenset[str] | None = None
    if view_key == "today":
        today_start, today_end = _today_window(tzid)
        default_start = today_start - timedelta(days=past_window_days)
        default_end = today_end
    elif view_key == "overdue":
        default_start, default_end = now - timedelta(days=365), now
        exclude = frozenset({"COMPLETED"})
        overdue = True
    else:
        default_start, default_end = now, now + timedelta(days=90)
        exclude = frozenset({"COMPLETED"})
    window_start = default_start if start_at is None else start_at
    window_end = default_end if end_at is None else end_at
    if window_end <= window_start:
        raise InvalidPayloadError("end 必须晚于 start")
    return window_start, window_end, overdue, exclude


async def _resolve_vtodo_calendar_ids(
    session: Any,
    user_id: int,
    requested: list[int] | None,
) -> list[int]:
    rows = await CollectionService().list_calendars(session, user_id)
    owned = {row.id: row for row in rows}
    if requested:
        selected = []
        for collection_id in requested:
            row = owned.get(collection_id)
            if row is None:
                raise NotFoundError("日历不存在", calendar_id=collection_id)
            selected.append(row)
    else:
        selected = list(rows)
    return [row.id for row in selected if _VTODO in row.supported_components]


async def _first_writable_vtodo(session: Any, user_id: int, *, overlay_view: bool) -> Any:
    rows = await CollectionService().list_calendars(session, user_id)
    vtodo_rows = [row for row in rows if _VTODO in row.supported_components]
    for row in vtodo_rows:
        if row.is_writable:
            return row
    if overlay_view:
        for row in vtodo_rows:
            return row
    raise InvalidPayloadError(
        "没有可写入的待办日历。请用 calendar_list 选 writable=true 且包含 VTODO 的日历"
    )


async def _require_vtodo_calendar(session: Any, user_id: int, calendar_id: int) -> Any:
    rows = await CollectionService().list_calendars(session, user_id)
    for row in rows:
        if int(row.id) != int(calendar_id):
            continue
        if _VTODO not in row.supported_components:
            raise InvalidPayloadError("该日历不支持 VTODO", calendar_id=calendar_id)
        return row
    raise NotFoundError("日历不存在", calendar_id=calendar_id)


async def _keyword_search(
    session: Any,
    user_id: int,
    tzid: str,
    *,
    query: str,
    start_at: datetime | None,
    end_at: datetime | None,
    calendars: list[int] | None,
    tags_any: list[str] | None,
    tags_all: list[str] | None,
    status: str | None,
    limit: int,
) -> dict[str, Any]:
    calendar_ids: list[int] | None = calendars
    if calendars is not None:
        calendar_ids = await _resolve_vtodo_calendar_ids(session, user_id, calendars)
        if not calendar_ids:
            return {"items": []}
    result = await SearchService(current_runtime()).search(
        session,
        user_id,
        query=query,
        kinds={"task"},
        start=start_at,
        end=end_at,
        calendars=calendar_ids,
        addressbooks=None,
        tags_any=tags_any,
        tags_all=tags_all,
        tags_not=None,
        status=status,
        priority=None,
        source=None,
        limit=limit,
        cursor=None,
        apply_overlay=apply_overlay_view(),
    )
    return {"items": [search_hit_summary(hit, tzid) for hit in result.tasks]}


async def _agenda_items(
    session: Any,
    tzid: str,
    occurrences: list[Any],
    *,
    tags_any: list[str] | None,
    tags_all: list[str] | None,
    status: str | None,
    exclude_statuses: frozenset[str] | None,
    needle: str | None,
    overdue_now: datetime | None,
    limit: int,
    include_overlay: bool,
) -> list[dict[str, Any]]:
    rows = occurrences
    if overdue_now is not None:
        rows = [row for row in rows if _is_overdue(row, overdue_now)]
    unique_ids = list(
        dict.fromkeys(rid for row in rows if (rid := _todo_resource_id(row)) is not None)
    )
    tag_map = await TagService().list_for_resources(session, unique_ids, order_by="name")
    any_set = _norm_tag_set(tags_any)
    all_set = _norm_tag_set(tags_all)
    if any_set or all_set:
        allowed: set[int] = set()
        for resource_id in unique_ids:
            names = {tag.name for tag in tag_map.get(resource_id, [])}
            if _matches_tags(names, tags_any=any_set, tags_all=all_set):
                allowed.add(resource_id)
        rows = [row for row in rows if _todo_resource_id(row) in allowed]
        unique_ids = [resource_id for resource_id in unique_ids if resource_id in allowed]
    parsed_map: dict[int, Any] = {}
    need_parse = bool(status) or bool(exclude_statuses) or bool(needle)
    if need_parse and unique_ids:
        parsed_map = await _parsed_tasks(session, unique_ids, tzid)
        status_key = status.casefold() if status else ""
        excluded = {item.casefold() for item in exclude_statuses} if exclude_statuses else set()
        needle_key = needle.casefold() if needle else ""
        filtered: list[Any] = []
        for row in rows:
            parsed = parsed_map.get(_todo_resource_id(row) or -1)
            current_status = (parsed.status or "") if parsed is not None else ""
            if status_key and current_status.casefold() != status_key:
                continue
            if excluded and current_status.casefold() in excluded:
                continue
            if needle_key:
                blob = " ".join(
                    part
                    for part in (
                        None if parsed is None else parsed.summary,
                        None if parsed is None else parsed.description,
                        None if parsed is None else parsed.location,
                    )
                    if part
                ).casefold()
                if needle_key not in blob:
                    continue
            filtered.append(row)
        rows = filtered
    page = rows[:limit]
    return [
        occurrence_summary(
            row,
            tzid,
            tags=[tag.name for tag in tag_map.get(_todo_resource_id(row) or -1, [])],
            include_overlay=include_overlay,
        )
        for row in page
    ]


def _is_overdue(row: Any, now: datetime) -> bool:
    start = row.instance_start
    end = row.instance_end
    marker = start if start == end else end
    return bool(marker < now)


def _norm_tag_set(values: list[str] | None) -> set[str]:
    if not values:
        return set()
    return {normalize_tag_name(item) for item in values if item.strip()}


def _matches_tags(names: set[str], *, tags_any: set[str], tags_all: set[str]) -> bool:
    if tags_any and not names & tags_any:
        return False
    return not (tags_all and not tags_all <= names)


async def _parsed_tasks(session: Any, resource_ids: list[int], tzid: str) -> dict[int, Any]:
    parsed_map: dict[int, Any] = {}
    for resource_id in resource_ids:
        resource = await load_owned_resource(session, "task", resource_id)
        parsed_map[resource_id] = await asyncio.to_thread(
            parse_ical, resource.raw_data, default_tzid=tzid
        )
    return parsed_map


def _task_fields(
    *,
    summary: str,
    due: str | None,
    dtstart: str | None,
    time_type: str | None,
    tzid: str | None,
    default_tzid: str,
    description: str | None,
    location: str | None,
    status: str | None,
    classification: str | None,
    rrule: str | None,
    categories: list[str] | None,
    percent_complete: int | None,
    priority: int | None,
    alarms: list[AlarmIn] | None = None,
) -> TaskFields:
    title = summary.strip()
    if not title:
        raise InvalidPayloadError("summary 不能为空")
    resolved_tzid = tzid or default_tzid
    start_at = _parse_optional_temporal(dtstart, resolved_tzid)
    due_at = _parse_optional_temporal(due, resolved_tzid)
    sample = start_at if start_at is not None else due_at
    resolved_type = time_type
    if resolved_type is None and sample is not None:
        resolved_type = infer_time_type(sample, resolved_tzid)
    field_tzid = resolved_tzid if sample is not None else tzid
    return TaskFields(
        summary=title,
        time_type=resolved_type,
        dtstart=start_at,
        due=due_at,
        tzid=field_tzid,
        description=description,
        location=location,
        status=status,
        classification=classification,
        rrule=rrule,
        categories=list(categories or []),
        percent_complete=percent_complete,
        priority=priority,
        alarms=None
        if alarms is None
        else parse_alarm_specs([item.model_dump() for item in alarms]),
    )


def _partial_task_fields(
    *,
    summary: str | None,
    due: str | None,
    dtstart: str | None,
    time_type: str | None,
    tzid: str | None,
    default_tzid: str,
    description: str | None,
    location: str | None,
    status: str | None,
    classification: str | None,
    rrule: str | None,
    categories: list[str] | None,
    percent_complete: int | None,
    completed: str | None,
    priority: int | None,
    alarms: list[AlarmIn] | None = None,
) -> PartialTaskFields:
    kwargs: dict[str, Any] = {}
    if summary is not None:
        kwargs["summary"] = summary
    if description is not None:
        kwargs["description"] = description
    if location is not None:
        kwargs["location"] = location
    if status is not None:
        kwargs["status"] = status
    if classification is not None:
        kwargs["classification"] = classification
    if time_type is not None:
        kwargs["time_type"] = time_type
    resolved_tzid = tzid or default_tzid
    if dtstart is not None:
        kwargs["dtstart"] = parse_create_temporal(dtstart, resolved_tzid)
    if due is not None:
        kwargs["due"] = parse_create_temporal(due, resolved_tzid)
    if tzid is not None:
        kwargs["tzid"] = tzid
    if rrule is not None:
        kwargs["rrule"] = rrule
    if categories is not None:
        kwargs["categories"] = categories
    if percent_complete is not None:
        kwargs["percent_complete"] = percent_complete
    if completed is not None:
        parsed_completed = parse_create_temporal(completed, resolved_tzid)
        if not isinstance(parsed_completed, datetime):
            raise InvalidPayloadError("completed 必须是 datetime")
        kwargs["completed"] = parsed_completed
    if priority is not None:
        kwargs["priority"] = priority
    if alarms is not None:
        kwargs["alarms"] = parse_alarm_specs([item.model_dump() for item in alarms])
    if "time_type" not in kwargs:
        sample = kwargs.get("dtstart", kwargs.get("due"))
        if isinstance(sample, date):
            kwargs["time_type"] = infer_time_type(sample, resolved_tzid)
    return PartialTaskFields(**kwargs)


def _parse_optional_temporal(value: str | None, tzid: str) -> date | datetime | None:
    token = _blank_to_none(value)
    if token is None:
        return None
    return parse_create_temporal(token, tzid)
