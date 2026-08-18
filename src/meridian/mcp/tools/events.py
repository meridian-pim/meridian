"""Event 工具：搜索、读取、创建、更新、删除、恢复与历史。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from mcp.server import MCPServer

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
from meridian.formats.ical.from_fields import PartialFields
from meridian.mcp.context import (
    create_with_client_token,
    current_principal,
    current_runtime,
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
    rows = await CollectionService().list_calendars(session, user_id)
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


async def _resolve_create_calendar(session: Any, user_id: int, calendar_id: int | None) -> int:
    rows = await CollectionService().list_calendars(session, user_id)
    if calendar_id is None:
        for row in rows:
            if row.is_writable and _VEVENT in row.supported_components:
                return int(row.id)
        raise InvalidPayloadError(
            "没有可写的 VEVENT 日历。请用 calendar_list 查看 writable=true "
            "且 supported_components 含 VEVENT 的日历（通常 source_type=local）"
        )
    for row in rows:
        if int(row.id) != int(calendar_id):
            continue
        if _VEVENT not in row.supported_components:
            raise InvalidPayloadError("该日历不支持 VEVENT", calendar_id=calendar_id)
        return int(row.id)
    raise NotFoundError("日历不存在", calendar_id=calendar_id)


async def _occurrence_items(
    session: Any,
    rows: list[Any],
    tzid: str,
    *,
    tags_any: list[str] | None,
    tags_all: list[str] | None,
    limit: int,
) -> list[dict[str, Any]]:
    unique_ids = list(dict.fromkeys(int(row.resource_id) for row in rows))
    tag_map = await TagService().list_for_resources(session, unique_ids)
    items: list[dict[str, Any]] = []
    for row in rows:
        names = [tag.name for tag in tag_map.get(int(row.resource_id), [])]
        if not _matches_tag_filters(set(names), tags_any=tags_any, tags_all=tags_all):
            continue
        items.append(occurrence_summary(row, tzid, tags=names))
        if len(items) >= limit:
            break
    return items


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
    if tzid is not None:
        kwargs["tzid"] = tzid
    if time_type is not None:
        kwargs["time_type"] = time_type
    elif parsed_start is not None:
        kwargs["time_type"] = infer_time_type(parsed_start, tzid or tzid_context)
    return PartialFields(**kwargs)


def _write_body(result: Any, collection_id: int, *, resource_id: int) -> dict[str, Any]:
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
        principal = current_principal()
        runtime = current_runtime()
        try:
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
                    rows = await EventService(runtime).list_occurrences(
                        session,
                        calendar_ids,
                        window_start,
                        window_end,
                        component_type=_VEVENT,
                        default_tzid=principal.tzid,
                    )
                    items = await _occurrence_items(
                        session,
                        rows,
                        principal.tzid,
                        tags_any=tags_any,
                        tags_all=tags_all,
                        limit=cap,
                    )
                    return {"items": items}
                if source_value is not None and not calendar_ids:
                    return {"items": []}
                result = await SearchService(runtime).search(
                    session,
                    principal.user_id,
                    query=query,
                    kinds={"event"},
                    start=start_at,
                    end=end_at,
                    calendars=(
                        calendar_ids if calendars is not None or source_value is not None else None
                    ),
                    addressbooks=None,
                    tags_any=tags_any,
                    tags_all=tags_all,
                    tags_not=None,
                    status=status,
                    priority=None,
                    source=source_value,
                    limit=cap,
                    cursor=None,
                )
                return {"items": [search_hit_summary(hit, principal.tzid) for hit in result.events]}
        except Exception as exc:
            wrap_domain(exc)

    @server.tool(
        name="event_get",
        description=(
            "按 id 读取一条事件。id 可以是数字资源 id，或 uid: 前缀的 iCalendar UID。"
            "先用 event_search 找到 id，再调本工具看详情。"
            "默认只返回摘要（标题、时间、状态、标签、是否重复）；"
            "detail=true 才返回 description / location / classification / categories / rrule。"
            "不含 raw_ical。已删除的事件请改用 event_history 或 event_restore。"
        ),
    )
    async def event_get(id: str, detail: bool = False) -> dict[str, Any]:
        principal = current_principal()
        try:
            async with mcp_session() as session:
                resource = await load_owned_resource(session, "event", id)
                return await event_or_task_body(session, resource, principal.tzid, detail=detail)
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
            "指定只读日历（external / generated）会失败，请改用 calendar_list 里 "
            "writable=true 且 source_type=local 的日历。"
            "tzid 默认用户时区。time_type 不传则按 dtstart 推断："
            "纯日期为 date，带时区为 zoned。"
            "description / location / status / classification / rrule / categories 可选。"
            "client_token：可选幂等键。同一用户、同一 token 重复调用不会新建，"
            "而是返回原先那条事件且 replayed=true。"
            "detail=true 返回完整字段。"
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
        client_token: str | None = None,
        detail: bool = False,
    ) -> dict[str, Any]:
        principal = current_principal()
        runtime = current_runtime()
        try:
            async with mcp_session() as session:
                target_calendar = await _resolve_create_calendar(
                    session, principal.user_id, calendar_id
                )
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
                )
                resource_id = result if isinstance(result, int) else result.resource_id
                resource = await load_owned_resource(session, "event", resource_id)
                body = await event_or_task_body(session, resource, principal.tzid, detail=detail)
                if not isinstance(result, int):
                    body = {**write_result_body(result, resource.collection_id), **body}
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
            "rrule / categories 均为可选补丁。"
            "scope：all（默认，改整组重复）/ this（仅此实例）/ this_and_future"
            "（从此实例起拆成两条）。this 与 this_and_future 必须带 recurrence_id"
            "（来自 event_search 返回的实例）。"
            "if_match：可选 ETag，用于并发保护，不匹配会失败。"
            "detail=true 时附加更新后的事件字段。"
            "写入只读日历会失败，请改用 writable=true 的本地日历。"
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
        scope: str = "all",
        recurrence_id: str | None = None,
        if_match: str | None = None,
        detail: bool = False,
    ) -> dict[str, Any]:
        principal = current_principal()
        runtime = current_runtime()
        try:
            async with mcp_session() as session:
                resource = await load_owned_resource(session, "event", id)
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
                )
                result = await EventWriteService(runtime).update(
                    session,
                    principal.user_id,
                    resource.id,
                    fields,
                    mcp_write_meta(if_match=if_match or None),
                    scope=as_recurrence_scope(scope),
                    recurrence_id=recurrence_id,
                )
                body = _write_body(result, resource.collection_id, resource_id=resource.id)
                if not detail:
                    return body
                updated = await load_owned_resource(session, "event", resource.id)
                body["event"] = await event_or_task_body(
                    session, updated, principal.tzid, detail=True
                )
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
            "只读日历上的删除会失败。"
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
                resource = await load_owned_resource(session, "event", id)
                result = await EventWriteService(runtime).delete(
                    session,
                    principal.user_id,
                    resource.id,
                    mcp_write_meta(if_match=if_match or None),
                    scope=as_recurrence_scope(scope),
                    recurrence_id=recurrence_id,
                )
                return _write_body(result, resource.collection_id, resource_id=resource.id)
        except Exception as exc:
            wrap_domain(exc)

    @server.tool(
        name="event_restore",
        description=(
            "恢复事件。id 为数字或 uid:...，可指向已删除的事件。"
            "不传 version_no：从回收站恢复（该事件必须已在回收站）。"
            "传 version_no：回滚到该历史版本，可对未删除事件使用。"
            "先用 event_history 查看 version_no。"
            "只读日历上的恢复会失败。"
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
