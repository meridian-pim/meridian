"""VEVENT REST：列表展开实例、创建、PATCH、重复范围、occurrences。"""

from __future__ import annotations

import asyncio
import json
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import JSONResponse

from meridian.api.deps import ApiSession, ApiUser, resource_service, rest_write_meta
from meridian.api.pagination import clamp_limit, decode_cursor, encode_cursor
from meridian.api.schemas import EventCreateIn, EventPatchIn, PageOut
from meridian.api.v1.typed_resources import load_typed_resource
from meridian.core.clock import get_clock
from meridian.core.errors import InvalidPayloadError, NotFoundError
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import CollectionService
from meridian.domain.events.schemas import EventFields, RecurrenceScope, SplitResult
from meridian.domain.events.service import EventService
from meridian.domain.events.write import EventWriteService
from meridian.domain.resources.schemas import PutResult
from meridian.domain.tags.schemas import normalize_tag_name
from meridian.domain.tags.service import TagService
from meridian.formats.ical.from_fields import PartialFields
from meridian.formats.ical.parse import parse as parse_ical

router = APIRouter(prefix="/events", tags=["events"])

_PATCH_KEYS = (
    "summary",
    "description",
    "location",
    "status",
    "classification",
    "time_type",
    "dtstart",
    "dtend",
    "due",
    "tzid",
    "rrule",
    "categories",
    "percent_complete",
    "completed",
    "priority",
)


def parse_json_temporal(value: object) -> date | datetime:
    """JSON 日期 ``YYYY-MM-DD`` → date；带 Z/offset 的 ISO datetime → datetime。"""
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return value
    if not isinstance(value, str) or not value.strip():
        raise InvalidPayloadError("非法日期时间", value=value)
    text = value.strip()
    if len(text) == 10 and text[4] == "-" and text[7] == "-":
        try:
            return date.fromisoformat(text)
        except ValueError as exc:
            raise InvalidPayloadError("非法日期时间", value=value) from exc
    try:
        return datetime.fromisoformat(text)
    except ValueError as exc:
        raise InvalidPayloadError("非法日期时间", value=value) from exc


def parse_optional_temporal(value: object | None) -> date | datetime | None:
    if value is None:
        return None
    return parse_json_temporal(value)


def require_aware_dt(name: str, value: datetime) -> datetime:
    if value.tzinfo is None:
        raise InvalidPayloadError(f"{name} 必须是 aware datetime", field=name)
    return value


def require_window(start: datetime, end: datetime) -> tuple[datetime, datetime]:
    start_at = require_aware_dt("start", start)
    end_at = require_aware_dt("end", end)
    if end_at <= start_at:
        raise InvalidPayloadError("end 必须晚于 start")
    return start_at, end_at


async def optional_json_object(request: Request) -> dict[str, Any] | None:
    content_type = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    if content_type != "application/json":
        return None
    try:
        payload = await request.json()
    except (ValueError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise InvalidPayloadError("非法 JSON") from exc
    if payload is None:
        return None
    if not isinstance(payload, dict):
        raise InvalidPayloadError("请求体必须是对象")
    return payload


def scope_from(
    query_scope: str | None,
    query_rid: str | None,
    body: dict[str, Any] | None,
) -> tuple[RecurrenceScope, str | None]:
    payload = body or {}
    raw_scope = query_scope or payload.get("scope") or "all"
    if query_rid is not None:
        rid: object = query_rid
    else:
        rid = payload.get("recurrence_id")
    parsed = as_recurrence_scope(str(raw_scope))
    if rid is None or rid == "":
        return parsed, None
    return parsed, str(rid)


def as_recurrence_scope(value: str) -> RecurrenceScope:
    if value == "this":
        return "this"
    if value == "this_and_future":
        return "this_and_future"
    if value == "all":
        return "all"
    raise InvalidPayloadError("非法编辑范围", scope=value)


def partial_from_dump(data: dict[str, Any]) -> PartialFields:
    kwargs: dict[str, Any] = {}
    for name in _PATCH_KEYS:
        if name not in data:
            continue
        value = data[name]
        if name in {"dtstart", "dtend", "due", "completed"}:
            if value is None:
                kwargs[name] = None
                continue
            parsed = parse_json_temporal(value)
            if name == "completed" and not isinstance(parsed, datetime):
                raise InvalidPayloadError("completed 必须是 datetime")
            kwargs[name] = parsed
            continue
        if name == "time_type" and value is None:
            raise InvalidPayloadError("time_type 不能为空")
        kwargs[name] = value
    return PartialFields(**kwargs)


def put_result_body(result: PutResult, collection_id: int) -> dict[str, Any]:
    return {
        "id": result.resource_id,
        "href": result.href,
        "etag": result.etag,
        "uid": result.uid,
        "collection_id": collection_id,
    }


def write_result_body(result: PutResult | SplitResult, collection_id: int) -> dict[str, Any]:
    if isinstance(result, SplitResult):
        return {
            "original": put_result_body(result.original, collection_id),
            "created": put_result_body(result.created, collection_id),
        }
    return put_result_body(result, collection_id)


def _format_point(point: Any) -> str:
    if point.is_all_day:
        return str(point.as_date.isoformat())
    kind = str(point.time_type)
    if kind == "utc":
        return str(point.utc.isoformat())
    if point.tzid:
        return str(point.local.replace(tzinfo=ZoneInfo(point.tzid)).isoformat())
    return str(point.local.isoformat())


async def parsed_resource_body(
    session: Any,
    resource: Any,
    user: Any,
    *,
    include_raw: bool = True,
) -> dict[str, Any]:
    parsed = await asyncio.to_thread(parse_ical, resource.raw_data, default_tzid=user.default_tzid)
    tags = await TagService().list_for_resource(session, resource.id)
    start = parsed.span.start
    body: dict[str, Any] = {
        "id": resource.id,
        "href": resource.href,
        "etag": resource.etag,
        "uid": resource.uid or parsed.uid,
        "collection_id": resource.collection_id,
        "component_type": parsed.component_type,
        "summary": parsed.summary,
        "description": parsed.description,
        "location": parsed.location,
        "status": parsed.status,
        "classification": parsed.classification,
        "categories": list(parsed.categories),
        "rrule": parsed.rrule,
        "time_type": str(start.time_type),
        "tzid": start.tzid,
        "dtstart": None if parsed.undated else _format_point(start),
        "dtend": None if parsed.undated else _format_point(parsed.span.end),
        "tags": [tag.name for tag in tags],
        "is_recurring": parsed.is_recurring,
        "undated": parsed.undated,
    }
    if parsed.component_type == "VTODO":
        body["due"] = _format_point(parsed.due) if parsed.due is not None else None
        body["percent_complete"] = parsed.percent_complete
        body["completed"] = (
            parsed.completed_utc.isoformat() if parsed.completed_utc is not None else None
        )
        body["priority"] = parsed.priority
    if include_raw:
        body["raw_data"] = resource.raw_data
    return body


async def resolve_calendar_ids(
    session: Any,
    user: Any,
    requested: list[int] | None,
    *,
    component: str,
) -> list[int]:
    rows = await CollectionService().list_calendars(session, user.id)
    owned = {row.id: row for row in rows}
    if requested:
        selected = []
        for collection_id in requested:
            row = owned.get(collection_id)
            if row is None:
                raise NotFoundError("日历不存在", calendar_id=collection_id)
            selected.append(row)
    else:
        selected = [row for row in rows if row.is_writable]
    return [row.id for row in selected if component in row.supported_components]


def _norm_tag_set(values: list[str] | None) -> set[str]:
    if not values:
        return set()
    return {normalize_tag_name(item) for item in values if item.strip()}


def _occ_key(row: Any) -> tuple[datetime, int, str]:
    return (row.instance_start, int(row.resource_id), row.recurrence_id or "")


def _matches_tags(
    names: set[str],
    *,
    tags_any: set[str],
    tags_all: set[str],
    tags_not: set[str],
) -> bool:
    if tags_not and names & tags_not:
        return False
    if tags_any and not names & tags_any:
        return False
    return not (tags_all and not tags_all <= names)


async def list_occurrence_page(
    session: Any,
    request: Request,
    user: Any,
    occurrences: list[Any],
    *,
    tags_any: list[str] | None,
    tags_all: list[str] | None,
    tags_not: list[str] | None,
    q: str | None,
    status: str | None,
    limit: int | None,
    cursor: str | None,
    exclude_statuses: frozenset[str] | None = None,
) -> PageOut:
    any_set = _norm_tag_set(tags_any)
    all_set = _norm_tag_set(tags_all)
    not_set = _norm_tag_set(tags_not)
    unique_ids = list(dict.fromkeys(int(row.resource_id) for row in occurrences))
    tag_map = await TagService().list_for_resources(session, unique_ids)
    if any_set or all_set or not_set:
        allowed: set[int] = set()
        for resource_id in unique_ids:
            names = {tag.name for tag in tag_map.get(resource_id, [])}
            if _matches_tags(names, tags_any=any_set, tags_all=all_set, tags_not=not_set):
                allowed.add(resource_id)
        occurrences = [row for row in occurrences if int(row.resource_id) in allowed]
        unique_ids = [resource_id for resource_id in unique_ids if resource_id in allowed]

    parsed_map: dict[int, tuple[Any, Any]] = {}
    if unique_ids:
        resources = resource_service(request)
        for resource_id in unique_ids:
            resource = await resources.get_owned(session, user.id, resource_id)
            parsed = await asyncio.to_thread(
                parse_ical, resource.raw_data, default_tzid=user.default_tzid
            )
            parsed_map[resource_id] = (resource, parsed)

    needle = q.strip().casefold() if q else ""
    status_key = status.casefold() if status else ""
    excluded = {item.casefold() for item in exclude_statuses} if exclude_statuses else set()
    filtered: list[Any] = []
    for row in occurrences:
        packed = parsed_map.get(int(row.resource_id))
        parsed_obj: Any | None = None if packed is None else packed[1]
        current_status = (parsed_obj.status or "") if parsed_obj is not None else ""
        if status_key and current_status.casefold() != status_key:
            continue
        if excluded and current_status.casefold() in excluded:
            continue
        if needle:
            blob = " ".join(
                part
                for part in (
                    None if parsed_obj is None else parsed_obj.summary,
                    None if parsed_obj is None else parsed_obj.description,
                    None if parsed_obj is None else parsed_obj.location,
                )
                if part
            ).casefold()
            if needle not in blob:
                continue
        filtered.append(row)

    cap = clamp_limit(limit)
    decoded = decode_cursor(cursor)
    if decoded is not None:
        try:
            mark = (
                datetime.fromisoformat(str(decoded["t"])),
                int(decoded["r"]),
                str(decoded.get("i") or ""),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise InvalidPayloadError("非法 cursor") from exc
        filtered = [row for row in filtered if _occ_key(row) > mark]
    extra = filtered[: cap + 1]
    next_cursor = None
    page = extra
    if len(extra) > cap:
        page = extra[:cap]
        last = page[-1]
        next_cursor = encode_cursor(
            {
                "t": last.instance_start.isoformat(),
                "r": last.resource_id,
                "i": last.recurrence_id or "",
            }
        )
    items = []
    for row in page:
        packed = parsed_map.get(int(row.resource_id))
        resource_obj: Any | None = None if packed is None else packed[0]
        parsed_obj = None if packed is None else packed[1]
        items.append(
            {
                "id": row.resource_id,
                "uid": None if resource_obj is None else resource_obj.uid,
                "collection_id": row.collection_id,
                "recurrence_id": row.recurrence_id,
                "instance_start": row.instance_start.isoformat(),
                "instance_end": row.instance_end.isoformat(),
                "summary": None if parsed_obj is None else parsed_obj.summary,
                "status": None if parsed_obj is None else parsed_obj.status,
                "tags": [tag.name for tag in tag_map.get(int(row.resource_id), [])],
                "etag": None if resource_obj is None else resource_obj.etag,
            }
        )
    return PageOut(items=items, next_cursor=next_cursor)


def delete_write_response(result: PutResult | int, collection_id: int) -> Response:
    if isinstance(result, int):
        return Response(status_code=204)
    return JSONResponse(content=put_result_body(result, collection_id))


@router.get("", summary="列出展开后的事件实例", response_model=PageOut)
async def list_events(
    request: Request,
    session: ApiSession,
    user: ApiUser,
    start: datetime = Query(..., description="窗口起点（含）"),
    end: datetime = Query(..., description="窗口终点（不含）"),
    calendars: list[int] | None = Query(default=None),
    tags_any: list[str] | None = Query(default=None),
    tags_all: list[str] | None = Query(default=None),
    tags_not: list[str] | None = Query(default=None),
    q: str | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int | None = Query(default=None),
    cursor: str | None = Query(default=None),
) -> PageOut:
    start_at, end_at = require_window(start, end)
    collection_ids = await resolve_calendar_ids(session, user, calendars, component="VEVENT")
    if not collection_ids:
        return PageOut(items=[], next_cursor=None)
    runtime: RuntimeSettings = request.state.runtime
    occurrences = await EventService(runtime).list_occurrences(
        session,
        collection_ids,
        start_at,
        end_at,
        component_type="VEVENT",
        default_tzid=user.default_tzid,
    )
    return await list_occurrence_page(
        session,
        request,
        user,
        occurrences,
        tags_any=tags_any,
        tags_all=tags_all,
        tags_not=tags_not,
        q=q,
        status=status,
        limit=limit,
        cursor=cursor,
    )


@router.post("", summary="创建事件", status_code=201)
async def create_event(
    body: EventCreateIn,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> dict[str, Any]:
    runtime: RuntimeSettings = request.state.runtime
    fields = EventFields(
        summary=body.summary,
        dtstart=parse_json_temporal(body.dtstart),
        time_type=body.time_type,
        dtend=parse_optional_temporal(body.dtend),
        tzid=body.tzid,
        description=body.description,
        location=body.location,
        status=body.status,
        classification=body.classification,
        rrule=body.rrule,
        categories=list(body.categories),
    )
    result = await EventWriteService(runtime).create(
        session,
        user.id,
        body.calendar_id,
        fields,
        rest_write_meta(request, user),
    )
    return put_result_body(result, body.calendar_id)


@router.get("/{resource_id}/occurrences", summary="单个事件的展开实例", response_model=PageOut)
async def list_event_occurrences(
    resource_id: str,
    request: Request,
    session: ApiSession,
    user: ApiUser,
    start: datetime = Query(..., description="窗口起点（含）"),
    end: datetime = Query(..., description="窗口终点（不含）"),
    limit: int | None = Query(default=None),
    cursor: str | None = Query(default=None),
) -> PageOut:
    start_at, end_at = require_window(start, end)
    resource = await load_typed_resource(session, request, user, "event", resource_id)
    runtime: RuntimeSettings = request.state.runtime
    occurrences = await EventService(runtime).list_occurrences(
        session,
        [resource.collection_id],
        start_at,
        end_at,
        component_type="VEVENT",
        default_tzid=user.default_tzid,
    )
    mine = [row for row in occurrences if int(row.resource_id) == int(resource.id)]
    return await list_occurrence_page(
        session,
        request,
        user,
        mine,
        tags_any=None,
        tags_all=None,
        tags_not=None,
        q=None,
        status=None,
        limit=limit,
        cursor=cursor,
    )


@router.get("/{resource_id}", summary="事件详情（主组件）")
async def get_event(
    resource_id: str,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> dict[str, Any]:
    resource = await load_typed_resource(session, request, user, "event", resource_id)
    return await parsed_resource_body(session, resource, user)


@router.patch("/{resource_id}", summary="更新事件")
async def patch_event(
    resource_id: str,
    body: EventPatchIn,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> dict[str, Any]:
    resource = await load_typed_resource(session, request, user, "event", resource_id)
    data = body.model_dump(exclude_unset=True)
    data.pop("scope", None)
    data.pop("recurrence_id", None)
    runtime: RuntimeSettings = request.state.runtime
    result = await EventWriteService(runtime).update(
        session,
        user.id,
        resource.id,
        partial_from_dump(data),
        rest_write_meta(request, user),
        scope=body.scope,
        recurrence_id=body.recurrence_id,
    )
    return write_result_body(result, resource.collection_id)


@router.delete("/{resource_id}", summary="删除事件")
async def delete_event(
    resource_id: str,
    request: Request,
    session: ApiSession,
    user: ApiUser,
    scope: str | None = Query(default=None),
    recurrence_id: str | None = Query(default=None),
) -> Response:
    resource = await load_typed_resource(session, request, user, "event", resource_id)
    extra = await optional_json_object(request)
    edit_scope, rid = scope_from(scope, recurrence_id, extra)
    runtime: RuntimeSettings = request.state.runtime
    result = await EventWriteService(runtime).delete(
        session,
        user.id,
        resource.id,
        rest_write_meta(request, user),
        scope=edit_scope,
        recurrence_id=rid,
    )
    return delete_write_response(result, resource.collection_id)


@router.post("/{resource_id}/copy", summary="复制到我的日历", status_code=201)
async def copy_event(
    resource_id: str,
    request: Request,
    session: ApiSession,
    user: ApiUser,
    to: int = Query(..., description="目标日历 id"),
) -> dict[str, Any]:
    resource = await load_typed_resource(session, request, user, "event", resource_id)
    runtime: RuntimeSettings = request.state.runtime
    result = await EventWriteService(runtime).copy_to_calendar(
        session,
        user.id,
        resource.id,
        to,
        rest_write_meta(request, user),
    )
    return put_result_body(result, to)


def today_window(tzid: str) -> tuple[datetime, datetime]:
    start = get_clock().now_in(tzid).replace(hour=0, minute=0, second=0, microsecond=0)
    return start, start + timedelta(days=1)
