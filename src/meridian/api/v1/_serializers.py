"""事件与待办 REST 共用的序列化辅助。"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.api.pagination import clamp_limit, decode_cursor, encode_cursor
from meridian.api.schemas.common import PageOut, ResourceWriteOut, TimeTypeIn
from meridian.api.schemas.events import (
    CalendarWriteOut,
    EventOccurrenceOut,
    EventOut,
    RecurrenceSplitOut,
)
from meridian.api.schemas.tasks import PriorityBandIn, TaskOut
from meridian.core.errors import InvalidPayloadError, NotFoundError
from meridian.db.models.calendar_index import CalendarIndex
from meridian.db.models.collection import DavCollection
from meridian.db.models.resource import DavResource
from meridian.domain.collections.service import CollectionService
from meridian.domain.events.schemas import RecurrenceScope, SplitResult
from meridian.domain.resources.schemas import PutResult
from meridian.domain.tags.schemas import normalize_tag_name
from meridian.domain.tags.service import TagService
from meridian.formats.ical.alarms import classify_alarms
from meridian.formats.ical.from_fields import PartialFields
from meridian.formats.ical.parse import parse as parse_ical

PATCH_KEYS = (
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
    "reminder_minutes",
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


def extract_patch_calendar_id(data: dict[str, Any], *, scope: str) -> int | None:
    """从 PATCH dump 取出 ``calendar_id``，并去掉非 iCalendar 字段。"""
    data.pop("scope", None)
    data.pop("recurrence_id", None)
    if "calendar_id" not in data:
        return None
    value = data.pop("calendar_id")
    if value is None:
        raise InvalidPayloadError("calendar_id 不能为空")
    dest = int(value)
    if scope != "all":
        raise InvalidPayloadError("跨日历移动只支持编辑全部实例", scope=scope)
    return dest


def partial_from_dump(data: dict[str, Any]) -> PartialFields:
    kwargs: dict[str, Any] = {}
    for name in PATCH_KEYS:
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
        if name == "reminder_minutes":
            if value is None:
                kwargs[name] = None
                continue
            if isinstance(value, bool) or not isinstance(value, int):
                raise InvalidPayloadError("reminder_minutes 必须是整数")
            if value < 0:
                raise InvalidPayloadError("reminder_minutes 不能为负数")
            kwargs[name] = value
            continue
        kwargs[name] = value
    return PartialFields(**kwargs)


def put_result_body(result: PutResult, collection_id: int) -> ResourceWriteOut:
    return ResourceWriteOut(
        id=result.resource_id,
        href=result.href,
        etag=result.etag,
        uid=result.uid,
        collection_id=collection_id,
    )


def write_result_body(
    result: PutResult | SplitResult, collection_id: int, **_: object
) -> CalendarWriteOut:
    if isinstance(result, SplitResult):
        return RecurrenceSplitOut(
            original=put_result_body(result.original, collection_id),
            created=put_result_body(result.created, collection_id),
        )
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


def _format_due(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.isoformat()


def _as_time_type(value: object) -> TimeTypeIn:
    text = str(value)
    if text == "date":
        return "date"
    if text == "floating":
        return "floating"
    if text == "zoned":
        return "zoned"
    if text == "utc":
        return "utc"
    raise InvalidPayloadError("非法 time_type", time_type=value)


def _optional_time_type(value: object | None) -> TimeTypeIn | None:
    if value is None:
        return None
    return _as_time_type(value)


async def parsed_resource_body(
    session: Any,
    resource: Any,
    user: Any,
) -> EventOut | TaskOut:
    parsed = await asyncio.to_thread(parse_ical, resource.raw_data, default_tzid=user.default_tzid)
    tags = await TagService().list_for_resource(session, resource.id)
    start = parsed.span.start
    alarm = classify_alarms(parsed.master)
    payload: dict[str, Any] = {
        "id": resource.id,
        "href": resource.href,
        "etag": resource.etag,
        "uid": resource.uid or parsed.uid,
        "collection_id": resource.collection_id,
        "summary": parsed.summary,
        "description": parsed.description,
        "location": parsed.location,
        "status": parsed.status,
        "classification": parsed.classification,
        "categories": list(parsed.categories),
        "rrule": parsed.rrule,
        "time_type": _as_time_type(start.time_type),
        "tzid": start.tzid,
        "dtstart": None if parsed.undated else _format_point(start),
        "dtend": None if parsed.undated else _format_point(parsed.span.end),
        "tags": [tag.name for tag in tags],
        "is_recurring": parsed.is_recurring,
        "undated": parsed.undated,
        "reminder_minutes": alarm.reminder_minutes,
        "alarm_complexity": alarm.complexity,
        "raw_data": resource.raw_data,
    }
    if parsed.component_type == "VTODO":
        payload["component_type"] = "VTODO"
        payload["due"] = _format_point(parsed.due) if parsed.due is not None else None
        payload["percent_complete"] = parsed.percent_complete
        payload["completed"] = (
            parsed.completed_utc.isoformat() if parsed.completed_utc is not None else None
        )
        payload["priority"] = parsed.priority
        return TaskOut.model_validate(payload)
    payload["component_type"] = "VEVENT"
    payload["priority"] = parsed.priority
    return EventOut.model_validate(payload)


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
        selected = list(rows)
    return [row.id for row in selected if component in row.supported_components]


def _norm_tag_set(values: list[str] | None) -> set[str]:
    if not values:
        return set()
    return {normalize_tag_name(item) for item in values if item.strip()}


# 无日期段排在所有有日期实例之后。sentinel 只用于元组比较，不写入响应。
_UNDATED_SORT_INSTANT = datetime.min.replace(tzinfo=UTC)
type OccKey = tuple[bool, datetime, int, str]


def _occ_key(row: Any) -> OccKey:
    start = row.instance_start
    if start is None:
        return (True, _UNDATED_SORT_INSTANT, int(row.resource_id), "")
    return (False, start, int(row.resource_id), row.recurrence_id or "")


def _occ_cursor_mark(decoded: dict[str, Any]) -> OccKey:
    """旧游标是 ``{t,r,i}``；无日期段是 ``{u:true,r}``。"""
    try:
        if decoded.get("u"):
            return (True, _UNDATED_SORT_INSTANT, int(decoded["r"]), "")
        return (
            False,
            datetime.fromisoformat(str(decoded["t"])),
            int(decoded["r"]),
            str(decoded.get("i") or ""),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise InvalidPayloadError("非法 cursor") from exc


def _encode_occ_cursor(row: Any) -> str:
    if row.instance_start is None:
        return encode_cursor({"u": True, "r": row.resource_id})
    return encode_cursor(
        {
            "t": row.instance_start.isoformat(),
            "r": row.resource_id,
            "i": row.recurrence_id or "",
        }
    )


def priority_band(value: int | None) -> PriorityBandIn:
    """与前端 ``priority.ts`` 相同：0/空 = none；1–4 高；5 中；其余低。"""
    if value is None or value == 0:
        return "none"
    if 1 <= value <= 4:
        return "high"
    if value == 5:
        return "medium"
    return "low"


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


async def _load_occurrence_projections(
    session: AsyncSession, resource_ids: list[int], user_id: int
) -> dict[int, dict[str, Any]]:
    """一次 JOIN 取出 occurrence 列表所需的投影列。has_alarms 用 calendar_index 投影。"""
    if not resource_ids:
        return {}
    stmt = (
        select(
            CalendarIndex.resource_id,
            CalendarIndex.summary,
            CalendarIndex.description,
            CalendarIndex.location,
            CalendarIndex.status,
            CalendarIndex.time_type,
            CalendarIndex.is_all_day,
            CalendarIndex.tzid,
            CalendarIndex.is_recurring,
            CalendarIndex.has_alarms,
            CalendarIndex.due_utc,
            CalendarIndex.priority,
            CalendarIndex.percent_complete,
            DavResource.uid,
            DavResource.etag,
            DavCollection.name,
            DavCollection.color,
        )
        .select_from(CalendarIndex)
        .join(DavResource, DavResource.id == CalendarIndex.resource_id)
        .join(DavCollection, DavCollection.id == DavResource.collection_id)
        .where(
            CalendarIndex.resource_id.in_(resource_ids),
            DavCollection.user_id == user_id,
            DavResource.deleted_at.is_(None),
        )
    )
    packed: dict[int, dict[str, Any]] = {}
    for row in (await session.execute(stmt)).all():
        packed[int(row.resource_id)] = {
            "uid": row.uid,
            "etag": row.etag,
            "summary": row.summary,
            "description": row.description,
            "location": row.location,
            "status": row.status,
            "time_type": row.time_type,
            "is_all_day": bool(row.is_all_day),
            "tzid": row.tzid,
            "is_recurring": bool(row.is_recurring),
            "has_alarms": bool(row.has_alarms),
            "due": row.due_utc,
            "priority": row.priority,
            "percent_complete": row.percent_complete,
            "collection_name": row.name,
            "collection_color": row.color,
        }
    return packed


async def load_generated_kinds(
    session: AsyncSession, resource_ids: list[int]
) -> dict[int, str | None]:
    """按 resource id 取出 ``dav_resources.generated_kind``。"""
    if not resource_ids:
        return {}
    stmt = select(DavResource.id, DavResource.generated_kind).where(
        DavResource.id.in_(resource_ids)
    )
    return {int(row.id): row.generated_kind for row in (await session.execute(stmt)).all()}


async def list_occurrence_page[T: EventOccurrenceOut](
    session: Any,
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
    priority: list[PriorityBandIn] | None = None,
    item_model: type[T],
    keep: Callable[[Any, dict[str, Any] | None], bool] | None = None,
) -> PageOut[T]:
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

    projected = await _load_occurrence_projections(session, unique_ids, int(user.id))

    needle = q.strip().casefold() if q else ""
    status_key = status.casefold() if status else ""
    excluded = {item.casefold() for item in exclude_statuses} if exclude_statuses else set()
    bands = frozenset(priority) if priority else frozenset()
    filtered: list[Any] = []
    for row in occurrences:
        packed = projected.get(int(row.resource_id))
        current_status = "" if packed is None else (packed["status"] or "")
        if status_key and current_status.casefold() != status_key:
            continue
        if excluded and current_status.casefold() in excluded:
            continue
        if bands:
            raw_priority = None if packed is None else packed["priority"]
            band_value = None if raw_priority is None else int(raw_priority)
            if priority_band(band_value) not in bands:
                continue
        if needle:
            blob = " ".join(
                part
                for part in (
                    None if packed is None else packed["summary"],
                    None if packed is None else packed["description"],
                    None if packed is None else packed["location"],
                )
                if part
            ).casefold()
            if needle not in blob:
                continue
        if keep is not None and not keep(row, packed):
            continue
        filtered.append(row)

    cap = clamp_limit(limit)
    filtered.sort(key=_occ_key)
    decoded = decode_cursor(cursor)
    if decoded is not None:
        mark = _occ_cursor_mark(decoded)
        filtered = [row for row in filtered if _occ_key(row) > mark]
    extra = filtered[: cap + 1]
    next_cursor = None
    page = extra
    if len(extra) > cap:
        page = extra[:cap]
        next_cursor = _encode_occ_cursor(page[-1])
    items: list[T] = []
    for row in page:
        packed = projected.get(int(row.resource_id))
        undated = row.instance_start is None
        items.append(
            item_model.model_validate(
                {
                    "id": row.resource_id,
                    "uid": None if packed is None else packed["uid"],
                    "collection_id": row.collection_id,
                    "recurrence_id": row.recurrence_id,
                    "instance_start": None if undated else row.instance_start.isoformat(),
                    "instance_end": None if undated else row.instance_end.isoformat(),
                    "summary": None if packed is None else packed["summary"],
                    "status": None if packed is None else packed["status"],
                    "tags": [tag.name for tag in tag_map.get(int(row.resource_id), [])],
                    "etag": None if packed is None else packed["etag"],
                    "location": None if packed is None else packed["location"],
                    "time_type": _optional_time_type(
                        None if packed is None else packed["time_type"]
                    ),
                    "is_all_day": False if packed is None else packed["is_all_day"],
                    "tzid": None if packed is None else packed["tzid"],
                    "is_recurring": False if packed is None else packed["is_recurring"],
                    "has_alarms": False if packed is None else packed["has_alarms"],
                    "due": None if packed is None else _format_due(packed["due"]),
                    "priority": None if packed is None else packed["priority"],
                    "percent_complete": None if packed is None else packed["percent_complete"],
                    "collection_name": None if packed is None else packed["collection_name"],
                    "collection_color": None if packed is None else packed["collection_color"],
                    "undated": undated,
                }
            )
        )
    return PageOut[T](items=items, next_cursor=next_cursor)


def delete_write_response(
    result: PutResult | int, collection_id: int
) -> ResourceWriteOut | Response:
    if isinstance(result, int):
        return Response(status_code=204)
    return put_result_body(result, collection_id)
