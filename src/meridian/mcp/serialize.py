"""MCP 返回值：时间带偏移 + 人类可读；默认摘要，detail=true 才给全文。"""

from __future__ import annotations

import asyncio
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from meridian.core.errors import InvalidPayloadError
from meridian.domain.events.schemas import RecurrenceScope
from meridian.domain.resources.schemas import PutResult
from meridian.domain.tags.service import TagService
from meridian.formats.ical.parse import parse as parse_ical
from meridian.formats.vcard.parse import parse as parse_vcard

_SCOPES: frozenset[str] = frozenset({"this", "this_and_future", "all"})


def clamp_limit(limit: int | None, *, default: int, maximum: int) -> int:
    if limit is None:
        return default
    if limit < 1:
        raise InvalidPayloadError("limit 必须为正整数", limit=limit)
    return min(limit, maximum)


def as_recurrence_scope(value: str | None) -> RecurrenceScope:
    raw = (value or "all").strip()
    if raw not in _SCOPES:
        raise InvalidPayloadError("非法编辑范围", scope=value)
    return raw  # type: ignore[return-value]


def format_datetime(value: datetime, tzid: str) -> dict[str, str]:
    aware = value if value.tzinfo is not None else value.replace(tzinfo=ZoneInfo("UTC"))
    local = aware.astimezone(ZoneInfo(tzid))
    return {
        "iso": local.isoformat(),
        "human": local.strftime("%Y-%m-%d %H:%M %Z"),
    }


def format_date(value: date) -> dict[str, str]:
    text = value.isoformat()
    return {"iso": text, "human": text}


def format_temporal(value: date | datetime | None, tzid: str) -> dict[str, str] | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return format_datetime(value, tzid)
    return format_date(value)


def calendar_summary(row: Any) -> dict[str, Any]:
    return {
        "id": row.id,
        "slug": row.slug,
        "name": row.name,
        "description": row.description,
        "color": row.color,
        "source_type": row.source_type,
        "writable": row.is_writable,
        "supported_components": list(row.supported_components),
    }


def put_result_summary(result: PutResult, collection_id: int) -> dict[str, Any]:
    return {
        "id": result.resource_id,
        "href": result.href,
        "etag": result.etag,
        "uid": result.uid,
        "collection_id": collection_id,
        "created": result.created,
    }


def write_result_body(
    result: Any, collection_id: int, *, resource_id: int | None = None
) -> dict[str, Any]:
    """``PutResult`` / 拆分结果 / 软删。

    领域 ``delete`` 返回的 int 是 sync_seq，不是 resource id。软删请传 ``resource_id``。
    """
    if isinstance(result, int):
        return {
            "id": resource_id if resource_id is not None else result,
            "deleted": True,
            "collection_id": collection_id,
        }
    original = getattr(result, "original", None)
    created = getattr(result, "created", None)
    if original is not None and created is not None:
        return {
            "original": put_result_summary(original, collection_id),
            "created": put_result_summary(created, collection_id),
        }
    return put_result_summary(result, collection_id)


def occurrence_summary(row: Any, tzid: str, *, tags: list[str] | None = None) -> dict[str, Any]:
    return {
        "id": row.resource_id,
        "collection_id": row.collection_id,
        "recurrence_id": row.recurrence_id,
        "instance_start": format_datetime(row.instance_start, tzid),
        "instance_end": format_datetime(row.instance_end, tzid),
        "tags": list(tags or []),
    }


def tag_count_summary(row: Any) -> dict[str, Any]:
    return {
        "name": row.name,
        "display_name": row.display_name,
        "color": row.color,
        "event_count": row.event_count,
        "task_count": row.task_count,
        "contact_count": row.contact_count,
    }


def search_result_body(result: Any, tzid: str) -> dict[str, Any]:
    # MCP 本轮仍只返回一等 events/tasks/contacts；不加 plugin_hits，也不补 time_records。
    return {
        "events": [search_hit_summary(hit, tzid) for hit in result.events],
        "tasks": [search_hit_summary(hit, tzid) for hit in result.tasks],
        "contacts": [search_hit_summary(hit, tzid) for hit in result.contacts],
        "items": [search_hit_summary(hit, tzid) for hit in result.items],
    }


def search_hit_summary(hit: Any, tzid: str) -> dict[str, Any]:
    body: dict[str, Any] = {
        "kind": hit.kind,
        "id": hit.resource_id,
        "collection_id": hit.collection_id,
        "uid": hit.uid,
        "summary": hit.summary,
        "snippet": hit.snippet,
        "score": hit.score,
        "instance_start": format_temporal(hit.instance_start, tzid),
    }
    extra = dict(hit.extra or {})
    for key in ("status", "priority", "source_type"):
        if key in extra:
            body[key] = extra[key]
    return body


def history_summary(row: Any) -> dict[str, Any]:
    return {
        "version_no": row.version_no,
        "change_type": row.change_type,
        "actor_type": row.actor_type,
        "actor_id": row.actor_id,
        "source": row.source,
        "created_at": format_datetime(row.created_at, "UTC") if row.created_at else None,
        "restored_from": row.restored_from,
    }


def _format_point(point: Any, tzid: str) -> dict[str, str] | None:
    if point is None:
        return None
    if point.is_all_day:
        return format_date(point.as_date)
    kind = str(point.time_type)
    if kind == "utc":
        return format_datetime(point.utc, tzid)
    if point.tzid:
        local = point.local.replace(tzinfo=ZoneInfo(point.tzid))
        return format_datetime(local, tzid)
    return format_datetime(point.local.replace(tzinfo=ZoneInfo(tzid)), tzid)


async def event_or_task_body(
    session: Any,
    resource: Any,
    tzid: str,
    *,
    detail: bool,
) -> dict[str, Any]:
    parsed = await asyncio.to_thread(parse_ical, resource.raw_data, default_tzid=tzid)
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
        "status": parsed.status,
        "tags": [tag.name for tag in tags],
        "time_type": str(start.time_type),
        "tzid": start.tzid,
        "dtstart": None if parsed.undated else _format_point(start, tzid),
        "dtend": None if parsed.undated else _format_point(parsed.span.end, tzid),
        "is_recurring": parsed.is_recurring,
        "undated": parsed.undated,
    }
    if parsed.component_type == "VTODO":
        body["due"] = _format_point(parsed.due, tzid) if parsed.due is not None else None
        body["percent_complete"] = parsed.percent_complete
        body["priority"] = parsed.priority
    if detail:
        body["description"] = parsed.description
        body["location"] = parsed.location
        body["classification"] = parsed.classification
        body["categories"] = list(parsed.categories)
        body["rrule"] = parsed.rrule
        if parsed.component_type == "VTODO":
            body["completed"] = (
                format_datetime(parsed.completed_utc, tzid)
                if parsed.completed_utc is not None
                else None
            )
    return body


async def contact_body(
    session: Any,
    resource: Any,
    index: Any | None,
    *,
    detail: bool,
) -> dict[str, Any]:
    parsed = await asyncio.to_thread(parse_vcard, resource.raw_data)
    tags = await TagService().list_for_resource(session, resource.id)
    body: dict[str, Any] = {
        "id": resource.id,
        "href": resource.href,
        "etag": resource.etag,
        "uid": resource.uid or parsed.uid,
        "collection_id": resource.collection_id,
        "fn": parsed.fn,
        "organization": parsed.organization,
        "tags": [tag.name for tag in tags],
    }
    if index is not None:
        body["display_name"] = index.display_name
    if detail:
        body["notes"] = parsed.notes
        body["emails"] = [item.value for item in parsed.emails]
        body["phones"] = [item.value for item in parsed.phones]
        body["job_title"] = parsed.job_title
        body["dates"] = [
            {
                "kind": item.kind,
                "month": item.month,
                "day": item.day,
                "year": item.year,
                "label": item.label,
            }
            for item in parsed.dates
        ]
    return body
