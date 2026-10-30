"""MCP 返回值：时间带偏移 + 人类可读；默认摘要，detail=true 才给全文。"""

from __future__ import annotations

import asyncio
import copy
from datetime import date, datetime
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

from meridian.core.clock import get_clock
from meridian.core.errors import InvalidPayloadError, NotFoundError
from meridian.domain.events.schemas import RecurrenceScope
from meridian.domain.overlay.apply import view_etag
from meridian.domain.overlay.patch import event_fields_from_patch, task_fields_from_patch
from meridian.domain.overlay.service import OverlayService
from meridian.domain.resources.schemas import PutResult
from meridian.domain.search.schemas import search_hit_public_id
from meridian.domain.tags.service import TagService
from meridian.formats.ical.alarms import classify_alarms
from meridian.formats.ical.from_fields import from_event_fields, from_task_fields
from meridian.formats.ical.parse import parse as parse_ical
from meridian.formats.ical.serialize import serialize
from meridian.formats.ical.structure import CalComponent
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


def calendar_writable(row: Any, *, overlay_view: bool) -> bool:
    """覆盖后令牌对只读日历也可经 sidecar 写入；原文令牌仍看 ``is_writable``。"""
    return bool(getattr(row, "is_writable", False)) or overlay_view


def calendar_summary(row: Any, *, overlay_view: bool = False) -> dict[str, Any]:
    return {
        "id": row.id,
        "slug": row.slug,
        "name": row.name,
        "description": row.description,
        "color": row.color,
        "source_type": row.source_type,
        "writable": calendar_writable(row, overlay_view=overlay_view),
        "supported_components": list(row.supported_components),
    }


def put_result_summary(result: PutResult, collection_id: int) -> dict[str, Any]:
    ident: int | str = result.resource_id
    if int(result.resource_id) <= 0 and result.href:
        ident = result.href
    return {
        "id": ident,
        "href": result.href,
        "etag": result.etag,
        "uid": result.uid,
        "collection_id": collection_id,
        "created": result.created,
    }


def write_result_body(
    result: Any, collection_id: int, *, resource_id: int | str | None = None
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


def occurrence_summary(
    row: Any, tzid: str, *, tags: list[str] | None = None, include_overlay: bool = False
) -> dict[str, Any]:
    rid = getattr(row, "resource_id", None)
    ident: int | str = f"uid:{getattr(row, 'uid', '')}" if rid is None else rid
    etag = None
    if include_overlay:
        etag = getattr(row, "view_etag", None)
    if etag is None:
        etag = getattr(row, "etag", None)
    body: dict[str, Any] = {
        "id": ident,
        "collection_id": row.collection_id,
        "recurrence_id": row.recurrence_id,
        "instance_start": format_datetime(row.instance_start, tzid)
        if getattr(row, "instance_start", None) is not None
        else None,
        "instance_end": format_datetime(row.instance_end, tzid)
        if getattr(row, "instance_end", None) is not None
        else None,
        "tags": list(tags or []),
    }
    if include_overlay:
        overlay = getattr(row, "overlay", "none")
        body["overlay"] = overlay
        body["overlay_hidden"] = bool(getattr(row, "overlay_hidden", overlay == "hide"))
    if etag is not None:
        body["etag"] = etag
    return body


def overlay_row_summary(row: Any, tzid: str = "UTC") -> dict[str, Any]:
    range_start = getattr(row, "range_start", None)
    return {
        "kind": str(row.kind),
        "scope": str(row.scope),
        "patch": dict(row.patch or {}),
        "overlay_rev": row.overlay_rev,
        "recurrence_id": row.recurrence_id,
        "range_start": format_datetime(range_start, tzid) if range_start is not None else None,
        "uid": row.uid,
        "collection_id": row.collection_id,
        "resource_id": row.resource_id,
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
        "id": search_hit_public_id(hit),
        "collection_id": hit.collection_id,
        "uid": hit.uid,
        "summary": hit.summary,
        "snippet": hit.snippet,
        "score": hit.score,
        "instance_start": format_temporal(hit.instance_start, tzid),
        "overlay": getattr(hit, "overlay", "none"),
        "overlay_hidden": bool(getattr(hit, "overlay_hidden", False)),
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
    apply_overlay: bool = False,
    user_id: int | None = None,
) -> dict[str, Any]:
    parsed = await asyncio.to_thread(parse_ical, resource.raw_data, default_tzid=tzid)
    overlay_rev = 0
    original_etag = getattr(resource, "etag", None)
    if apply_overlay and user_id is not None:
        overlay = OverlayService()
        uid = resource.uid or parsed.uid
        applied = await overlay.apply_component(
            session,
            user_id,
            resource.collection_id,
            uid,
            parsed.master,
            recurrence_id=None,
            instance_start=None,
        )
        overlay_rev = await overlay.max_rev_for_uid(session, user_id, resource.collection_id, uid)
        if applied is not parsed.master:
            tree = copy.deepcopy(parsed.tree)
            _replace_master(tree, applied)
            parsed = await asyncio.to_thread(parse_ical, serialize(tree), default_tzid=tzid)
    resource_id = getattr(resource, "id", None)
    tags: list[Any] = []
    if isinstance(resource_id, int):
        tags = await TagService().list_for_resource(session, resource_id, order_by="name")
    start = parsed.span.start
    etag = view_etag(original_etag, overlay_rev) if apply_overlay else original_etag
    body: dict[str, Any] = {
        "id": resource.id,
        "href": resource.href,
        "etag": etag,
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
        alarm_view = classify_alarms(parsed.master)
        body["description"] = parsed.description
        body["location"] = parsed.location
        body["classification"] = parsed.classification
        body["categories"] = list(parsed.categories)
        body["rrule"] = parsed.rrule
        body["alarms"] = [
            {
                "trigger_type": item.trigger_type,
                "offset_minutes": item.offset_minutes,
                "related": item.related,
                "at": item.at.isoformat() if item.at is not None else None,
            }
            for item in alarm_view.alarms
        ]
        body["alarm_complexity"] = alarm_view.complexity
        body["unsupported_alarm_count"] = alarm_view.unsupported_count
        if parsed.component_type == "VTODO":
            body["completed"] = (
                format_datetime(parsed.completed_utc, tzid)
                if parsed.completed_utc is not None
                else None
            )
    return body


async def overlay_add_body(
    session: Any,
    target: Any,
    tzid: str,
    *,
    detail: bool,
    user_id: int,
) -> dict[str, Any]:
    overlay = OverlayService()
    add = await overlay.get_add_for_user_uid(
        session, user_id, target.uid, component_type=target.component_type
    )
    if add is None:
        raise NotFoundError("资源不存在", uid=target.uid)
    now = get_clock().now()
    if target.component_type == "VTODO":
        raw = from_task_fields(task_fields_from_patch(add.patch), uid=target.uid, dtstamp=now)
    else:
        raw = from_event_fields(event_fields_from_patch(add.patch), uid=target.uid, dtstamp=now)
    href = f"uid:{target.uid}"
    resource = SimpleNamespace(
        id=href,
        href=href,
        etag=None,
        uid=target.uid,
        collection_id=target.collection_id,
        raw_data=raw.decode() if isinstance(raw, (bytes, bytearray)) else raw,
    )
    return await event_or_task_body(
        session, resource, tzid, detail=detail, apply_overlay=True, user_id=user_id
    )


def _replace_master(tree: CalComponent, master: CalComponent) -> None:
    for index, child in enumerate(tree.components):
        if child.name == master.name and child.get("RECURRENCE-ID") is None:
            tree.components[index] = master
            return
    tree.components.append(master)


async def contact_body(
    session: Any,
    resource: Any,
    index: Any | None,
    *,
    detail: bool,
) -> dict[str, Any]:
    parsed = await asyncio.to_thread(parse_vcard, resource.raw_data)
    tags = await TagService().list_for_resource(session, resource.id, order_by="name")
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
