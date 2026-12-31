"""Event 工具：搜索、读取、创建、更新、删除、恢复与历史。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from mcp.server import MCPServer

from meridian.api.schemas.events import AlarmIn
from meridian.core.errors import InvalidPayloadError, NotFoundError
from meridian.domain.collections.service import CollectionService
from meridian.domain.events.schemas import EventFields
from meridian.domain.events.service import EventService
from meridian.domain.events.write import EventWriteService
from meridian.domain.history.service import HistoryService
from meridian.domain.resources.schemas import PutResult
from meridian.domain.resources.service import ResourceService
from meridian.domain.search.service import SearchService
from meridian.domain.tags.schemas import normalize_tag_name
from meridian.domain.tags.service import TagService
from meridian.domain.trash.service import TrashService
from meridian.formats.ical.alarms import parse_alarm_specs
from meridian.formats.ical.from_fields import PartialFields
from meridian.mcp.context import (
    apply_overlay_view,
    calendar_visible,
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
    parse_create_temporal,
    parse_optional_range,
    parse_time_range,
)

_VEVENT = "VEVENT"
_SOURCES = frozenset({"local", "external", "generated"})


def _is_blank(value: str | None) -> bool:
    return value is None or value.strip() == ""


def _normalize_source(source: str | None) -> str | None:
    if source is None:
        return None
    value = source.strip()
    if value == "":
        return None
    if value not in _SOURCES:
        raise InvalidPayloadError("非法 source", source=source)
    return value


def _require_window(
    start_at: datetime | None,
    end_at: datetime | None,
    start: str | None,
    tzid: str,
    week_start: int,
) -> tuple[datetime, datetime]:
    if start_at is not None and end_at is not None:
        if start_at >= end_at:
            raise InvalidPayloadError("start 必须早于 end")
        return start_at, end_at
    if start is not None and not _is_blank(start) and end_at is None:
        return parse_time_range(start, tzid, week_start=week_start)
    raise InvalidPayloadError(
        "议程查询需要完整时间窗口，请同时传 start 与 end，或使用 today / this week / next N days"
    )


def _matches_tag_filters(
    names: set[str],
    *,
    tags_any: list[str] | None,
    tags_all: list[str] | None,
) -> bool:
    any_set = {normalize_tag_name(item) for item in (tags_any or []) if item.strip()}
    all_set = {normalize_tag_name(item) for item in (tags_all or []) if item.strip()}
    if any_set and names.isdisjoint(any_set):
        return False
    return not (all_set and not all_set <= names)


async def _resolve_calendar_ids(
    session: Any,
    user_id: int,
    requested: list[int] | None,
    *,
    source: str | None = None,
) -> list[int]:
    rows = [
        row
        for row in await CollectionService().list_calendars(session, user_id)
        if calendar_visible(row)
    ]
    owned = {int(row.id): row for row in rows}
    if requested is not None:
        selected = []
        for collection_id in requested:
            row = owned.get(int(collection_id))
            if row is None:
                raise NotFoundError("日历不存在", calendar_id=collection_id)
            selected.append(row)
    else:
        selected = list(rows)
    if source is not None:
        selected = [row for row in selected if row.source_type == source]
    return [int(row.id) for row in selected if _VEVENT in row.supported_components]


async def _resolve_create_calendar(
    session: Any, user_id: int, calendar_id: int | None, *, overlay_view: bool
) -> Any:
    rows = [
        row
        for row in await CollectionService().list_calendars(session, user_id)
        if calendar_visible(row)
    ]
    if calendar_id is None:
        vevent_rows = [row for row in rows if _VEVENT in row.supported_components]
        for row in vevent_rows:
            if row.is_writable:
                return row
        if overlay_view:
            for row in vevent_rows:
                return row
        raise InvalidPayloadError(
            "没有可写的 VEVENT 日历。请用 calendar_list 查看 writable=true "
            "且 supported_components 含 VEVENT 的日历（覆盖后令牌含只读日历，原文令牌通常 "
            "source_type=local）"
        )
    for row in rows:
        if int(row.id) != int(calendar_id):
            continue
        if _VEVENT not in row.supported_components:
            raise InvalidPayloadError("该日历不支持 VEVENT", calendar_id=calendar_id)
        return row
    raise NotFoundError("日历不存在", calendar_id=calendar_id)


def _resource_id(row: Any) -> int | None:
    rid = getattr(row, "resource_id", None)
    if rid is None:
        return None
    return int(rid)


async def _occurrence_items(
    session: Any,
    rows: list[Any],
    tzid: str,
    *,
    tags_any: list[str] | None,
    tags_all: list[str] | None,
    limit: int,
    include_overlay: bool,
) -> list[dict[str, Any]]:
    unique_ids = list(dict.fromkeys(rid for row in rows if (rid := _resource_id(row)) is not None))
    tag_map = await TagService().list_for_resources(session, unique_ids, order_by="name")
    items: list[dict[str, Any]] = []
    for row in rows:
        rid = _resource_id(row)
        names = [tag.name for tag in tag_map.get(rid, [])] if rid is not None else []
        if not _matches_tag_filters(set(names), tags_any=tags_any, tags_all=tags_all):
            continue
        items.append(occurrence_summary(row, tzid, tags=names, include_overlay=include_overlay))
        if len(items) >= limit:
            break
    return items


async def event_search_payload(
    *,
    query: str | None,
    start: str | None,
    end: str | None,
    calendars: list[int] | None,
    tags_any: list[str] | None,
    tags_all: list[str] | None,
    status: str | None,
    source: str | None,
    limit: int | None,
    apply_overlay: bool,
    include_overlay: bool,
) -> dict[str, Any]:
    principal = current_principal()
    runtime = current_runtime()
    async with mcp_session() as session:
        cap = clamp_limit(limit, runtime)
        source_value = _normalize_source(source)
        start_at, end_at = parse_optional_range(
            start, end, principal.tzid, week_start=principal.week_start
        )
        calendar_ids = await _resolve_calendar_ids(
            session, principal.user_id, calendars, source=source_value
        )
        if _is_blank(query):
            if start_at is None and end_at is None:
                start_at, end_at = parse_time_range(
                    "today", principal.tzid, week_start=principal.week_start
                )
            window_start, window_end = _require_window(
                start_at, end_at, start, principal.tzid, principal.week_start
            )
            if not calendar_ids:
                return {"items": []}
            rows = await EventService(runtime).list_occurrence_views(
                session,
                principal.user_id,
                calendar_ids,
                window_start,
                window_end,
                component_type=_VEVENT,
                default_tzid=principal.tzid,
                apply_overlay=apply_overlay,
            )
            items = await _occurrence_items(
                session,
                rows,
                principal.tzid,
                tags_any=tags_any,
                tags_all=tags_all,
                limit=cap,
                include_overlay=include_overlay,
            )
            return {"items": items}
        if not calendar_ids:
            return {"items": []}
        result = await SearchService(runtime).search(
            session,
            principal.user_id,
            query=query,
            kinds={"event"},
            start=start_at,
            end=end_at,
            calendars=calendar_ids,
            addressbooks=None,
            tags_any=tags_any,
            tags_all=tags_all,
            tags_not=None,
            status=status,
            priority=None,
            source=source_value,
            limit=cap,
            cursor=None,
            apply_overlay=apply_overlay,
        )
        return {"items": [search_hit_summary(hit, principal.tzid) for hit in result.events]}


async def _event_detail_body(session: Any, id: str | int, *, detail: bool) -> dict[str, Any]:
    principal = current_principal()
    overlay = apply_overlay_view()
    if overlay:
        target = await load_calendar_target(session, "event", id)
        if target.resource is None:
            return await overlay_add_body(
                session, target, principal.tzid, detail=detail, user_id=principal.user_id
            )
        resource = target.resource
    else:
        resource = await load_owned_resource(session, "event", id)
    return await event_or_task_body(
        session,
        resource,
        principal.tzid,
        detail=detail,
        apply_overlay=overlay,
        user_id=principal.user_id,
    )


async def _event_write_ref(session: Any, id: str) -> tuple[int | str, int, int | str]:
    """返回 (write_ref, collection_id, public_id)。"""
    if apply_overlay_view():
        target = await load_calendar_target(session, "event", id)
        public = target.public_id
        write_ref: int | str = public if target.resource is None else target.resource.id
        return write_ref, target.collection_id, public
    resource = await load_owned_resource(session, "event", id)
    return resource.id, resource.collection_id, resource.id


def _event_fields(
    *,
    summary: str,
    dtstart: str,
    tzid: str,
    time_type: str | None,
    dtend: str | None,
    description: str | None,
    location: str | None,
    status: str | None,
    classification: str | None,
    rrule: str | None,
    categories: list[str] | None,
    alarms: list[AlarmIn] | None = None,
) -> EventFields:
    parsed_start = parse_create_temporal(dtstart, tzid)
    parsed_end = None if dtend is None else parse_create_temporal(dtend, tzid)
    return EventFields(
        summary=summary,
        dtstart=parsed_start,
        time_type=time_type or infer_time_type(parsed_start, tzid),
        dtend=parsed_end,
        tzid=tzid,
        description=description,
        location=location,
        status=status,
        classification=classification,
        rrule=rrule,
        categories=list(categories or []),
        alarms=None
        if alarms is None
        else parse_alarm_specs([item.model_dump() for item in alarms]),
    )


def _event_patch(
    *,
    tzid_context: str,
    summary: str | None,
    dtstart: str | None,
    time_type: str | None,
    dtend: str | None,
    tzid: str | None,
    description: str | None,
    location: str | None,
    status: str | None,
    classification: str | None,
    rrule: str | None,
    categories: list[str] | None,
    alarms: list[AlarmIn] | None = None,
) -> PartialFields:
    kwargs: dict[str, Any] = {}
    parse_tzid = tzid or tzid_context
    parsed_start = None
    if dtstart is not None:
        parsed_start = parse_create_temporal(dtstart, parse_tzid)
        kwargs["dtstart"] = parsed_start
    if dtend is not None:
        kwargs["dtend"] = parse_create_temporal(dtend, parse_tzid)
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
    if rrule is not None:
        kwargs["rrule"] = rrule
    if categories is not None:
        kwargs["categories"] = list(categories)
    if alarms is not None:
        kwargs["alarms"] = parse_alarm_specs([item.model_dump() for item in alarms])
    if tzid is not None:
        kwargs["tzid"] = tzid
    if time_type is not None:
        kwargs["time_type"] = time_type
    elif parsed_start is not None:
        kwargs["time_type"] = infer_time_type(parsed_start, tzid or tzid_context)
    return PartialFields(**kwargs)


def _write_body(result: Any, collection_id: int, *, resource_id: int | str) -> dict[str, Any]:
    return write_result_body(result, collection_id, resource_id=resource_id)


def _history_version_body(row: Any, *, detail: bool) -> dict[str, Any]:
    body = history_summary(row)
    body["content_hash"] = row.content_hash
    if detail:
        body["raw_data"] = row.raw_data
    return body


def register(server: MCPServer[Any]) -> None:
    @server.tool(
        name="event_search",
        description=(
            "查看或搜索当前用户的事件。"
            "无 query（或缺省/空白）时走议程：按时间窗口展开 VEVENT 实例，"
            "适合「今天有什么安排」「这周有哪些会」。"
            "有关键词时走搜索，适合「找牙医」「下周考试」。"
            "start / end：ISO 8601 或相对短语 today / tomorrow / this week / next N days；"
            "议程查询都不传则默认今天（用户时区，week_start 决定「本周」起点）。"
            "关键词搜索不传时间则不限窗口。"
            "只传 start 时，用该短语或日期自己的窗口。"
            "calendars：日历数字 id 列表；不传则用当前用户全部日历（含只读订阅）；"
            "传入不属于自己的 id 会报 not_found。"
            "tags_any：命中任一标签即可；tags_all：必须同时具备这些标签。"
            "status：事件状态（如 CONFIRMED），仅关键词搜索时生效。"
            "source：日历来源 local / external / generated。"
            "limit：返回条数；未传用默认值，超过上限会被钳制，小于 1 会报错。"
            "覆盖后令牌返回已叠覆盖层的实例（含 overlay 标记）；原文令牌看到 raw。"
        ),
    )
    async def event_search(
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
        overlay = apply_overlay_view()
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
                apply_overlay=overlay,
                include_overlay=overlay,
            )
        except Exception as exc:
            wrap_domain(exc)

    @server.tool(
        name="event_get",
        description=(
            "按 id 读取一条事件。id 可以是数字资源 id，或 uid: 前缀的 iCalendar UID。"
            "先用 event_search 找到 id，再调本工具看详情。"
            "默认只返回摘要（标题、时间、状态、标签、是否重复）；"
            "detail=true 才返回 description / location / classification / categories / rrule / 受支持 DISPLAY alarms；复杂 VALARM 原样保留且不触发。"
            "description 支持 Markdown 标记与换行。"
            "不含 raw_ical。已删除的事件请改用 event_history 或 event_restore。"
            "覆盖后令牌详情已叠覆盖层；原文令牌返回 raw。"
        ),
    )
    async def event_get(id: str, detail: bool = False) -> dict[str, Any]:
        try:
            async with mcp_session() as session:
                return await _event_detail_body(session, id, detail=detail)
        except Exception as exc:
            wrap_domain(exc)

    @server.tool(
        name="event_create",
        description=(
            "创建一条事件（VEVENT）。适合「明天下午三点加一个牙医预约」。"
            "summary 必填。dtstart：YYYY-MM-DD 表示全天，或 ISO 8601 日期时间，"
            "也接受 today / tomorrow / this week / next N days。"
            "dtend 可选，格式同 dtstart。"
            "calendar_id 不传则写入第一个可写且支持 VEVENT 的日历；"
            "覆盖后令牌可以把只读日历当覆盖层新增目标；原文令牌指定只读日历会失败。"
            "tzid 默认用户时区。time_type 不传则按 dtstart 推断："
            "纯日期为 date，带时区为 zoned。"
            "description / location / status / classification / rrule / categories 可选；description 支持 Markdown 标记与换行。"
            "alarms 可选：支持的 DISPLAY 提醒数组；元素为 {trigger_type:'relative', offset_minutes:有符号分钟, related:'START'|'END'}，或 {trigger_type:'absolute', at:带时区 ISO 8601}。不支持的原始 VALARM 保持不变。"
            "client_token：可选幂等键。同一用户、同一 token 重复调用不会新建，"
            "而是返回原先那条事件且 replayed=true。"
            "detail=true 返回完整字段（含受支持 DISPLAY alarms）。"
        ),
    )
    async def event_create(
        summary: str,
        dtstart: str,
        calendar_id: int | None = None,
        time_type: str | None = None,
        dtend: str | None = None,
        tzid: str | None = None,
        description: str | None = None,
        location: str | None = None,
        status: str | None = None,
        classification: str | None = None,
        rrule: str | None = None,
        categories: list[str] | None = None,
        alarms: list[AlarmIn] | None = None,
        client_token: str | None = None,
        detail: bool = False,
    ) -> dict[str, Any]:
        principal = current_principal()
        runtime = current_runtime()
        try:
            async with mcp_session() as session:
                target = await _resolve_create_calendar(
                    session, principal.user_id, calendar_id, overlay_view=apply_overlay_view()
                )
                target_calendar = int(target.id)
                fields = _event_fields(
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
                    alarms=alarms,
                )
                writes = EventWriteService(runtime)

                async def _create() -> PutResult:
                    return await writes.create(
                        session,
                        principal.user_id,
                        target_calendar,
                        fields,
                        mcp_write_meta(),
                    )

                result, replayed = await create_with_client_token(
                    session,
                    scope="event_create",
                    client_token=client_token,
                    factory=_create,
                    bind_resource=bool(target.is_writable),
                )
                if isinstance(result, PutResult) and int(result.resource_id) <= 0:
                    body = write_result_body(result, target_calendar)
                    body["replayed"] = replayed
                    return body
                resource_id = result if isinstance(result, int) else result.resource_id
                body = await _event_detail_body(session, resource_id, detail=detail)
                if not isinstance(result, int):
                    body = {**write_result_body(result, target_calendar), **body}
                body["replayed"] = replayed
                return body
        except Exception as exc:
            wrap_domain(exc)

    @server.tool(
        name="event_update",
        description=(
            "更新已有事件。id 为数字或 uid:...。"
            "只传要改的字段，未传的保持不变。"
            "dtstart / dtend 格式与 event_create 相同，支持相对时间。"
            "time_type / tzid / description / location / status / classification / "
            "rrule / categories 均为可选补丁；description 支持 Markdown 标记与换行。"
            "alarms 传入时整体替换受支持的 DISPLAY 提醒；其它复杂 VALARM 原样保留。"
            "scope：all（默认，改整组重复）/ this（仅此实例）/ this_and_future"
            "（从此实例起拆成两条）。this 与 this_and_future 必须带 recurrence_id"
            "（来自 event_search 返回的实例）。"
            "if_match：可选 ETag，用于并发保护，不匹配会失败。"
            "detail=true 时附加更新后的事件字段。"
            "覆盖后令牌写入只读日历会走覆盖层；原文令牌写入只读日历会失败。"
        ),
    )
    async def event_update(
        id: str,
        summary: str | None = None,
        dtstart: str | None = None,
        time_type: str | None = None,
        dtend: str | None = None,
        tzid: str | None = None,
        description: str | None = None,
        location: str | None = None,
        status: str | None = None,
        classification: str | None = None,
        rrule: str | None = None,
        categories: list[str] | None = None,
        alarms: list[AlarmIn] | None = None,
        scope: str = "all",
        recurrence_id: str | None = None,
        if_match: str | None = None,
        detail: bool = False,
    ) -> dict[str, Any]:
        principal = current_principal()
        runtime = current_runtime()
        try:
            async with mcp_session() as session:
                write_ref, collection_id, public_id = await _event_write_ref(session, id)
                fields = _event_patch(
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
                    alarms=alarms,
                )
                result = await EventWriteService(runtime).update(
                    session,
                    principal.user_id,
                    write_ref,
                    fields,
                    mcp_write_meta(if_match=if_match or None),
                    scope=as_recurrence_scope(scope),
                    recurrence_id=recurrence_id,
                )
                body = _write_body(result, collection_id, resource_id=public_id)
                if not detail:
                    return body
                body["event"] = await _event_detail_body(session, public_id, detail=True)
                return body
        except Exception as exc:
            wrap_domain(exc)

    @server.tool(
        name="event_delete",
        description=(
            "删除事件。id 为数字或 uid:...。"
            "scope=all（默认）删除整条资源；this 排除单个重复实例；"
            "this_and_future 截断从此实例起的重复。"
            "this / this_and_future 必须提供 recurrence_id（来自 event_search）。"
            "if_match：可选 ETag。"
            "覆盖后令牌在只读日历上删除会隐藏（覆盖层）；原文令牌会失败。"
            "整条删除后可用 event_restore 从回收站恢复。"
        ),
    )
    async def event_delete(
        id: str,
        scope: str = "all",
        recurrence_id: str | None = None,
        if_match: str | None = None,
    ) -> dict[str, Any]:
        principal = current_principal()
        runtime = current_runtime()
        try:
            async with mcp_session() as session:
                write_ref, collection_id, public_id = await _event_write_ref(session, id)
                result = await EventWriteService(runtime).delete(
                    session,
                    principal.user_id,
                    write_ref,
                    mcp_write_meta(if_match=if_match or None),
                    scope=as_recurrence_scope(scope),
                    recurrence_id=recurrence_id,
                )
                return _write_body(result, collection_id, resource_id=public_id)
        except Exception as exc:
            wrap_domain(exc)

    @server.tool(
        name="event_restore",
        description=(
            "恢复事件。id 为数字或 uid:...，可指向已删除的事件。"
            "不传 version_no：从回收站恢复（该事件必须已在回收站）。"
            "传 version_no：回滚到该历史版本，可对未删除事件使用。"
            "先用 event_history 查看 version_no。"
            "只读日历上的恢复仍会失败（覆盖层请用 overlay_clear 取消隐藏）。"
        ),
    )
    async def event_restore(id: str, version_no: int | None = None) -> dict[str, Any]:
        principal = current_principal()
        runtime = current_runtime()
        try:
            async with mcp_session() as session:
                resource = await load_owned_resource(session, "event", id, include_deleted=True)
                if version_no is not None:
                    result = await ResourceService(runtime).restore(
                        session,
                        resource_id=resource.id,
                        version_no=version_no,
                        meta=mcp_write_meta(),
                    )
                else:
                    result = await TrashService(runtime).restore(
                        session, principal.user_id, resource.id, mcp_write_meta()
                    )
                return write_result_body(result, resource.collection_id)
        except Exception as exc:
            wrap_domain(exc)

    @server.tool(
        name="event_history",
        description=(
            "列出一条事件的历史版本，含已删除事件。"
            "id 为数字或 uid:...。"
            "versions 默认是摘要：version_no、change_type、actor_type、actor_id、"
            "source、created_at、restored_from。"
            "传 version_no 时额外返回该版本对象；默认含摘要字段和 content_hash，"
            "detail=true 才包含 raw_data（体积大，不要默认打开）。"
            "回滚请用 event_restore 并传入同一个 version_no。"
        ),
    )
    async def event_history(
        id: str,
        detail: bool = False,
        version_no: int | None = None,
    ) -> dict[str, Any]:
        try:
            async with mcp_session() as session:
                resource = await load_owned_resource(session, "event", id, include_deleted=True)
                history = HistoryService()
                versions = await history.list_for_user(
                    session, current_principal().user_id, resource.id
                )
                body: dict[str, Any] = {
                    "id": resource.id,
                    "versions": [history_summary(row) for row in versions],
                }
                if version_no is not None:
                    version = await history.get_version(session, resource.id, version_no)
                    body["version"] = _history_version_body(version, detail=detail)
                return body
        except Exception as exc:
            wrap_domain(exc)
