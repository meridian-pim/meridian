"""事件与待办 REST 共用的序列化辅助。"""

from __future__ import annotations

import asyncio
import copy
import json
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.api.deps import rest_token_scopes
from meridian.api.pagination import clamp_limit, decode_cursor, encode_cursor
from meridian.api.schemas.common import PageOut, ResourceWriteOut, TimeTypeIn
from meridian.api.schemas.events import (
    CalendarWriteOut,
    EventOccurrenceOut,
    EventOut,
    RecurrenceSplitOut,
)
from meridian.api.schemas.tasks import PriorityBandIn, TaskOut
from meridian.core.clock import get_clock
from meridian.core.errors import InvalidPayloadError, NotFoundError, PermissionDeniedError
from meridian.db.models.calendar_index import CalendarIndex
from meridian.db.models.collection import DavCollection
from meridian.db.models.resource import DavResource
from meridian.domain.collections.service import CollectionService
from meridian.domain.events.schemas import RecurrenceScope, SplitResult
from meridian.domain.events.write import range_start_from_recurrence_id
from meridian.domain.overlay.apply import (
    apply_component,
    apply_component_rows,
    merge_patches,
    row_matches,
    view_etag,
)
from meridian.domain.overlay.patch import event_fields_from_patch, task_fields_from_patch
from meridian.domain.overlay.resolve import CalendarTarget
from meridian.domain.overlay.schemas import (
    OverlayKind,
    OverlayOccurrenceIn,
    OverlayOccurrenceOut,
    OverlayRow,
)
from meridian.domain.overlay.service import OverlayService
from meridian.domain.resources.schemas import PutResult
from meridian.domain.resources.service import _check_match
from meridian.domain.tags.schemas import normalize_tag_name
from meridian.domain.tags.service import TagService
from meridian.domain.tasks.organization import bind_resource
from meridian.formats.ical.alarms import classify_alarms
from meridian.formats.ical.from_fields import PartialFields, from_event_fields, from_task_fields
from meridian.formats.ical.parse import parse as parse_ical
from meridian.formats.ical.recurrence import expand, format_recurrence_id
from meridian.formats.ical.serialize import serialize
from meridian.formats.ical.structure import CalComponent, CalProp
from meridian.formats.ical.timemodel import (
    TimePoint,
    classify_prop,
    format_time_value,
    resolve_tzid,
    shift,
    vtimezone_map,
)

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
    "alarms",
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


async def patch_project(
    request: Request,
    session: AsyncSession,
    uid: int,
    target: CalendarTarget,
    data: dict[str, Any],
    component: str,
    scope: str,
    moving: bool,
) -> ResourceWriteOut | None:
    """与正文编辑同事务，纯项目修改直接返回原资源，不进入 DAV 序列化。"""
    if not {"project_id", "project_revision"}.intersection(data):
        return None
    if rest_token_scopes(request) is not None:
        raise PermissionDeniedError("个人项目需要 Web 会话")
    if target.resource is None or scope != "all" or "project_id" not in data:
        raise InvalidPayloadError("项目仅适用于整个本地资源")
    row = await bind_resource(
        session,
        uid,
        target.resource.id,
        component,
        data.pop("project_id"),
        revision=data.pop("project_revision", None),
    )
    _check_match(row.etag, request.headers.get("if-match"))
    if data or moving:
        return None
    return ResourceWriteOut(
        id=row.id, href=row.href, etag=row.etag, uid=row.uid, collection_id=row.collection_id
    )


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
        if name == "alarms":
            from meridian.formats.ical.alarms import AlarmSpec

            kwargs[name] = [AlarmSpec(**alarm) for alarm in value]
            continue
        kwargs[name] = value
    return PartialFields(**kwargs)


def put_result_body(result: PutResult, collection_id: int) -> ResourceWriteOut:
    ident: int | str = result.resource_id
    if result.resource_id == 0 and result.uid:
        ident = f"uid:{result.uid}"
    return ResourceWriteOut(
        id=ident,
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
        try:
            return str(point.local.replace(tzinfo=ZoneInfo(point.tzid)).isoformat())
        except ZoneInfoNotFoundError:
            # 覆盖层/损坏 TZID 不应打成裸 500；退回 UTC 瞬时
            return str(point.utc.isoformat())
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


def _shift_task_due(
    due: TimePoint, delta: timedelta, tzid: str, tz_map: dict[str, CalComponent]
) -> TimePoint:
    """按截止字段自身的时区移动墙上时间，支持源文件内声明的时区。"""
    zone = resolve_tzid(due.tzid or tzid, tz_map)
    local = due.local + delta
    utc = local.replace(tzinfo=zone).astimezone(UTC)
    return replace(due, local=local, utc=utc)


def original_overlay_fields(
    raw: str, tzid: str, recurrence_id: str | None, rows: list[OverlayRow] | None = None
) -> dict[str, Any]:
    """提取指定原始实例的对比字段，保留源时区与空值。"""
    parsed = parse_ical(raw, default_tzid=tzid)
    start, end, due = parsed.span.start, parsed.span.end, parsed.due
    override = None
    tz_map = vtimezone_map(parsed.tree)
    anchor_time = None
    if recurrence_id:
        anchor = parsed.master.get("DTSTART") or parsed.master.get("DUE")
        anchor_time = range_start_from_recurrence_id(recurrence_id, canonical=True)
        try:
            point = classify_prop(
                CalProp("RECURRENCE-ID", anchor.params if anchor else (), recurrence_id),
                default_tzid=tzid,
                tz_map=tz_map,
            )
            window_start = point.utc - timedelta(days=1)
            window_end = point.utc + timedelta(days=1)
        except (ValueError, OverflowError) as exc:
            raise InvalidPayloadError("非法 recurrence_id", recurrence_id=recurrence_id) from exc
        override = next(
            (
                item
                for item in parsed.overrides
                if (rid := item.get("RECURRENCE-ID")) and rid.value == recurrence_id
            ),
            None,
        )
        if override is not None:
            # 例外可能被移到原窗口外。未指定结束时间时沿用系列时长。
            moved = override.get("DTSTART")
            start = classify_prop(moved, default_tzid=tzid, tz_map=tz_map) if moved else point
            finish = override.get("DTEND")
            end = (
                classify_prop(finish, default_tzid=tzid, tz_map=tz_map)
                if finish
                else shift(start, parsed.span.end.utc - parsed.span.start.utc, default_tzid=tzid)
            )
        else:
            candidates = expand(
                parsed,
                window_start=window_start,
                window_end=window_end,
                default_tzid=tzid,
            )
            occurrence = next(
                (item for item in candidates if item.recurrence_id == recurrence_id), None
            )
            if occurrence is None:
                raise NotFoundError("重复实例不存在", recurrence_id=recurrence_id)
            start, end = occurrence.start, occurrence.end
        if override and (deadline := override.get("DUE")):
            due = classify_prop(deadline, default_tzid=tzid, tz_map=tz_map)
        elif due is not None:
            # 按本地日历时间计算，避免跨夏令时时到期时间偏移一小时。
            due = _shift_task_due(due, start.local - parsed.span.start.local, tzid, tz_map)

    def value(name: str) -> str | None:
        component = override if override and override.get(name) else parsed.master
        return component.text(name)

    source = {
        name: (
            override.text(name.upper())
            if parsed.component_type == "VEVENT" and override is not None
            else value(name.upper())
        )
        for name in ("summary", "description", "location", "status")
    }
    points = {
        "start": start if value("DTSTART") is not None else None,
        "end": end if parsed.component_type == "VEVENT" and not parsed.undated else None,
        "due": due,
    }
    source.update({name: _format_point(point) if point else None for name, point in points.items()})
    current = source.copy()
    scopes = []
    restorable_fields: dict[str, list[str]] = {}
    if rows:
        probe = OverlayOccurrenceIn(
            collection_id=rows[0].collection_id,
            uid=parsed.uid,
            resource_id=None,
            recurrence_id=recurrence_id,
            instance_start=start.utc,
            instance_end=end.utc,
        )
        matches = [row for row in rows if row_matches(probe, row)]
        patch, _ = merge_patches(matches)
        for key in ("summary", "description", "location", "status"):
            if key in patch:
                changed = patch[key]
                current[key] = changed if isinstance(changed, str) else None
        current.update(_overlay_instance_times(parsed.component_type, points, patch, tzid, tz_map))
        if recurrence_id:
            if any(row.scope == "this" for row in matches):
                scopes.append("this")
            # 单次和未来窗口仅允许从原来的起点恢复，不能扩大到相邻窗口。
            if any(
                row.scope == "this_and_future" and row.range_start == anchor_time for row in rows
            ):
                scopes.append("this_and_future")
        scopes.append("all")
        # 与 clear_selected 的窗口匹配规则一致；all 包含整个 UID 的所有窗口。
        for scope in scopes:
            selected = [
                row
                for row in rows
                if row.kind == OverlayKind.PATCH
                and (
                    scope == "all"
                    or (
                        scope == "this"
                        and row.scope == scope
                        and row.recurrence_id == recurrence_id
                    )
                    or (
                        scope == "this_and_future"
                        and recurrence_id is not None
                        and row.scope == scope
                        and row.range_start == anchor_time
                    )
                )
            ]
            restorable_fields[scope] = sorted({key for row in selected for key in row.patch})
    return {
        **source,
        "current_text": current,
        "available_scopes": scopes,
        "restorable_fields": restorable_fields,
    }


def _overlay_instance_times(
    component_type: str,
    points: dict[str, TimePoint | None],
    patch: dict[str, object],
    tzid: str,
    tz_map: dict[str, CalComponent],
) -> dict[str, str | None]:
    # 先把实例的时间点写入组件，再用与 DAV 相同的时间补丁规则合成。
    time_patch: dict[str, object] = {
        key: patch[key] for key in ("dtstart", "dtend", "due", "time_type", "tzid") if key in patch
    }
    if not time_patch:
        return {}
    names = {"start": "DTSTART", "end": "DTEND", "due": "DUE"}
    source = CalComponent(name=component_type)
    for name, point in points.items():
        if point is not None:
            value, params = format_time_value(point)
            source.props.append(CalProp(names[name], params, value))
    applied = apply_component(source, time_patch)
    return {
        name: _format_point(classify_prop(prop, default_tzid=tzid, tz_map=tz_map))
        if (prop := applied.get(ical_name))
        else None
        for name, ical_name in names.items()
    }


async def parsed_resource_body(
    session: Any,
    resource: Any,
    user: Any,
    *,
    apply_overlay: bool = True,
) -> EventOut | TaskOut:
    parsed = await asyncio.to_thread(parse_ical, resource.raw_data, default_tzid=user.default_tzid)
    original_raw = resource.raw_data
    original_etag = resource.etag
    overlay_rev = 0
    if apply_overlay:
        overlay = OverlayService()
        uid = resource.uid or parsed.uid
        view = await overlay.view_for_uid(session, user.id, resource.collection_id, uid)
        applied = apply_component_rows(parsed.master, view.rows, resource.collection_id, uid)
        overlay_rev = view.revision
        if applied is not parsed.master:
            tree = copy.deepcopy(parsed.tree)
            _replace_master(tree, applied)
            parsed = await asyncio.to_thread(
                parse_ical, serialize(tree), default_tzid=user.default_tzid
            )
    tags = await TagService().list_for_resource(session, resource.id)
    original_text = original_raw if isinstance(original_raw, str) else original_raw.decode()
    payload = _parsed_to_payload(
        parsed,
        public_id=resource.id,
        href=resource.href,
        etag=view_etag(original_etag, overlay_rev),
        uid=resource.uid or parsed.uid,
        collection_id=resource.collection_id,
        tags=[tag.name for tag in tags],
        raw_data=original_text,
    )
    if parsed.component_type == "VTODO":
        return TaskOut.model_validate(payload)
    return EventOut.model_validate(payload)


async def parsed_overlay_add_body(
    session: Any,
    target: CalendarTarget,
    user: Any,
) -> EventOut | TaskOut:
    overlay = OverlayService()
    view = await overlay.view_for_uid(session, user.id, target.collection_id, target.uid)
    add = next((row for row in view.rows if row.id == target.overlay_id), None)
    if add is None:
        raise NotFoundError("资源不存在", uid=target.uid)
    now = get_clock().now()
    if target.component_type == "VTODO":
        raw = from_task_fields(task_fields_from_patch(add.patch), uid=target.uid, dtstamp=now)
    else:
        raw = from_event_fields(event_fields_from_patch(add.patch), uid=target.uid, dtstamp=now)
    parsed = await asyncio.to_thread(parse_ical, raw, default_tzid=user.default_tzid)
    applied = apply_component_rows(parsed.master, view.rows, target.collection_id, target.uid)
    if applied is not parsed.master:
        tree = copy.deepcopy(parsed.tree)
        _replace_master(tree, applied)
        parsed = await asyncio.to_thread(
            parse_ical, serialize(tree), default_tzid=user.default_tzid
        )
    raw_text = raw.decode() if isinstance(raw, (bytes, bytearray)) else str(raw)
    href = f"uid:{target.uid}"
    payload = _parsed_to_payload(
        parsed,
        public_id=href,
        href=href,
        etag=view_etag(None, view.revision),
        uid=target.uid,
        collection_id=target.collection_id,
        tags=[],
        raw_data=raw_text,
    )
    if parsed.component_type == "VTODO":
        return TaskOut.model_validate(payload)
    return EventOut.model_validate(payload)


def _replace_master(tree: CalComponent, master: CalComponent) -> None:
    for index, child in enumerate(tree.components):
        if child.name == master.name and child.get("RECURRENCE-ID") is None:
            tree.components[index] = master
            return
    tree.components.append(master)


def _parsed_to_payload(
    parsed: Any,
    *,
    public_id: int | str,
    href: str,
    etag: str,
    uid: str,
    collection_id: int,
    tags: list[str],
    raw_data: str,
) -> dict[str, Any]:
    start = parsed.span.start
    alarm = classify_alarms(parsed.master)
    payload: dict[str, Any] = {
        "id": public_id,
        "href": href,
        "etag": etag,
        "uid": uid,
        "collection_id": collection_id,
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
        "tags": tags,
        "is_recurring": parsed.is_recurring,
        "undated": parsed.undated,
        "reminder_minutes": alarm.reminder_minutes,
        "alarms": [
            {
                "trigger_type": item.trigger_type,
                "offset_minutes": item.offset_minutes,
                "related": item.related,
                "at": item.at,
            }
            for item in alarm.alarms
        ],
        "alarm_complexity": alarm.complexity,
        "unsupported_alarm_count": alarm.unsupported_count,
        "raw_data": raw_data,
    }
    if parsed.component_type == "VTODO":
        payload["component_type"] = "VTODO"
        payload["due"] = _format_point(parsed.due) if parsed.due is not None else None
        payload["percent_complete"] = parsed.percent_complete
        payload["completed"] = (
            parsed.completed_utc.isoformat() if parsed.completed_utc is not None else None
        )
        payload["priority"] = parsed.priority
        return payload
    payload["component_type"] = "VEVENT"
    payload["priority"] = parsed.priority
    return payload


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


def _row_resource_id(row: Any) -> int | None:
    rid = getattr(row, "resource_id", None)
    if rid is None:
        return None
    return int(rid)


def _is_overlay_view(row: Any) -> bool:
    return hasattr(row, "overlay")


def _occ_key(row: Any) -> OccKey:
    start = row.instance_start
    rid = _row_resource_id(row)
    rid_int = 0 if rid is None else rid
    if start is None:
        extra = f"uid:{getattr(row, 'uid', '')}" if rid is None else ""
        return (True, _UNDATED_SORT_INSTANT, rid_int, extra)
    extra = row.recurrence_id or ""
    if rid is None:
        extra = f"uid:{getattr(row, 'uid', '')}:{extra}"
    return (False, start, rid_int, extra)


def _occ_cursor_mark(decoded: dict[str, Any]) -> OccKey:
    """旧游标是 ``{t,r,i}``；无日期段是 ``{u:true,r}``；overlay-add 带 ``uid``。"""
    try:
        uid = decoded.get("uid")
        if decoded.get("u"):
            extra = f"uid:{uid}" if uid else ""
            return (True, _UNDATED_SORT_INSTANT, int(decoded["r"]), extra)
        rec = str(decoded.get("i") or "")
        extra = f"uid:{uid}:{rec}" if uid else rec
        return (
            False,
            datetime.fromisoformat(str(decoded["t"])),
            int(decoded["r"]),
            extra,
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise InvalidPayloadError("非法 cursor") from exc


def _encode_occ_cursor(row: Any) -> str:
    rid = _row_resource_id(row)
    if row.instance_start is None:
        payload: dict[str, Any] = {"u": True, "r": rid if rid is not None else 0}
        if rid is None:
            payload["uid"] = getattr(row, "uid", "")
        return encode_cursor(payload)
    payload = {
        "t": row.instance_start.isoformat(),
        "r": rid if rid is not None else 0,
        "i": row.recurrence_id or "",
    }
    if rid is None:
        payload["uid"] = getattr(row, "uid", "")
    return encode_cursor(payload)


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
            CalendarIndex.dtstart_local,
            CalendarIndex.dtstart_utc,
            CalendarIndex.due_utc,
            CalendarIndex.priority,
            CalendarIndex.percent_complete,
            DavResource.uid,
            DavResource.etag,
            DavResource.generation,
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
            "resource_revision": f"{row.generation}:{row.etag}",
            "summary": row.summary,
            "description": row.description,
            "location": row.location,
            "status": row.status,
            "time_type": row.time_type,
            "is_all_day": bool(row.is_all_day),
            "tzid": row.tzid,
            "is_recurring": bool(row.is_recurring),
            "has_alarms": bool(row.has_alarms),
            "dtstart_local": row.dtstart_local,
            "dtstart_utc": row.dtstart_utc,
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


async def _load_collection_labels(
    session: AsyncSession, collection_ids: list[int], user_id: int
) -> dict[int, dict[str, Any]]:
    if not collection_ids:
        return {}
    stmt = select(DavCollection.id, DavCollection.name, DavCollection.color).where(
        DavCollection.id.in_(collection_ids),
        DavCollection.user_id == user_id,
        DavCollection.deleted_at.is_(None),
    )
    return {
        int(row.id): {"name": row.name, "color": row.color}
        for row in (await session.execute(stmt)).all()
    }


def _view_text(row: Any, packed: dict[str, Any] | None, name: str) -> str | None:
    if _is_overlay_view(row):
        value = getattr(row, name, None)
        return value if isinstance(value, str) else None
    if packed is None:
        return None
    value = packed.get(name)
    return value if isinstance(value, str) else None


def _is_completed_occurrence(row: Any, packed: dict[str, Any] | None) -> bool:
    """识别主资源状态或完成百分比表示的已完成待办。"""
    status = getattr(row, "status", None)
    if status is None and packed is not None:
        status = packed.get("status")
    percent = getattr(row, "percent_complete", None)
    if percent is None and packed is not None:
        percent = packed.get("percent_complete")
    return str(status or "").casefold() == "completed" or percent == 100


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
    exclude_completed: bool = False,
    priority: list[PriorityBandIn] | None = None,
    item_model: type[T],
    keep: Callable[[Any, dict[str, Any] | None], bool] | None = None,
    descending: bool = False,
    include_resource_revision: bool = False,
    all_day_as_date: bool = True,
) -> PageOut[T]:
    """筛选并分页返回日历 occurrence；可保留 Widget API 原有的全天时间戳格式。"""
    any_set = _norm_tag_set(tags_any)
    all_set = _norm_tag_set(tags_all)
    not_set = _norm_tag_set(tags_not)
    unique_ids = list(
        dict.fromkeys(rid for row in occurrences if (rid := _row_resource_id(row)) is not None)
    )
    tag_map = await TagService().list_for_resources(session, unique_ids)
    if any_set or all_set or not_set:
        kept: list[Any] = []
        for row in occurrences:
            rid = _row_resource_id(row)
            names = {tag.name for tag in tag_map.get(rid, [])} if rid is not None else set()
            if _matches_tags(names, tags_any=any_set, tags_all=all_set, tags_not=not_set):
                kept.append(row)
        occurrences = kept
        unique_ids = list(
            dict.fromkeys(rid for row in occurrences if (rid := _row_resource_id(row)) is not None)
        )

    projected = await _load_occurrence_projections(session, unique_ids, int(user.id))

    needle = q.strip().casefold() if q else ""
    status_key = status.casefold() if status else ""
    excluded = {item.casefold() for item in exclude_statuses} if exclude_statuses else set()
    bands = frozenset(priority) if priority else frozenset()
    filtered: list[Any] = []
    for row in occurrences:
        rid = _row_resource_id(row)
        packed = None if rid is None else projected.get(rid)
        if _is_overlay_view(row):
            current_status = row.status or ""
            raw_priority = row.priority
        else:
            current_status = "" if packed is None else (packed["status"] or "")
            raw_priority = None if packed is None else packed["priority"]
        if status_key and current_status.casefold() != status_key:
            continue
        if excluded and current_status.casefold() in excluded:
            continue
        if exclude_completed and _is_completed_occurrence(row, packed):
            continue
        if bands:
            band_value = None if raw_priority is None else int(raw_priority)
            if priority_band(band_value) not in bands:
                continue
        if needle:
            blob = " ".join(
                part
                for part in (
                    _view_text(row, packed, "summary"),
                    _view_text(row, packed, "description"),
                    _view_text(row, packed, "location"),
                )
                if part
            ).casefold()
            if needle not in blob:
                continue
        if keep is not None and not keep(row, packed):
            continue
        filtered.append(row)

    cap = clamp_limit(limit)
    decoded = decode_cursor(cursor)
    if decoded is not None:
        mark = _occ_cursor_mark(decoded)
        if descending:
            # 已日期项倒序分页；无日期项固定留在最后并按游标正序续页。
            if mark[0]:
                filtered = [row for row in filtered if _occ_key(row) > mark]
            else:
                filtered = [row for row in filtered if _occ_key(row)[0] or _occ_key(row) < mark]
        else:
            filtered = [row for row in filtered if _occ_key(row) > mark]
    if descending:
        dated = [row for row in filtered if row.instance_start is not None]
        undated = [row for row in filtered if row.instance_start is None]
        dated.sort(key=_occ_key, reverse=True)
        undated.sort(key=_occ_key)
        filtered = dated + undated
    else:
        filtered.sort(key=_occ_key)
    extra = filtered[: cap + 1]
    next_cursor = None
    page = extra
    if len(extra) > cap:
        page = extra[:cap]
        next_cursor = _encode_occ_cursor(page[-1])
    add_collection_ids = list(
        dict.fromkeys(int(row.collection_id) for row in page if _row_resource_id(row) is None)
    )
    collection_labels = await _load_collection_labels(session, add_collection_ids, int(user.id))
    items: list[T] = []
    for row in page:
        values = _occurrence_item_dict(
            row,
            projected,
            tag_map,
            collection_labels,
            default_tzid=getattr(user, "default_tzid", None),
            all_day_as_date=all_day_as_date,
        )
        if include_resource_revision and isinstance(values["id"], int):
            values["resource_revision"] = projected.get(values["id"], {}).get("resource_revision")
        items.append(item_model.model_validate(values))
    return PageOut[T](items=items, next_cursor=next_cursor)


def _task_deadlines(raw: str, starts: dict[str, datetime], tzid: str) -> dict[str, datetime]:
    """同一待办仅解析一次，例外 DUE 优先，其余截止随实例的本地时间移动。"""
    parsed = parse_ical(raw, default_tzid=tzid)
    tz_map = vtimezone_map(parsed.tree)
    deadlines: dict[str, datetime] = {}
    for component in parsed.overrides:
        rid = component.get("RECURRENCE-ID")
        due = component.get("DUE")
        if rid and due:
            point = classify_prop(rid, default_tzid=tzid, tz_map=tz_map)
            key = format_recurrence_id(point)
            if key not in starts:
                continue
            # 旧索引允许导入未校验的例外 DUE。单项损坏时沿用母件间隔。
            try:
                deadlines[key] = classify_prop(due, default_tzid=tzid, tz_map=tz_map).utc
            except (InvalidPayloadError, ValueError, OverflowError):
                continue

    if parsed.due is not None:
        for recurrence_id, local in starts.items():
            if recurrence_id in deadlines:
                continue
            if local.tzinfo is not None:
                # 单次起点覆盖存成带偏移的瞬时，要在母件时区计算日历差。
                zone = resolve_tzid(parsed.span.start.tzid or tzid, tz_map)
                local = local.astimezone(zone).replace(tzinfo=None)
            deadlines[recurrence_id] = _shift_task_due(
                parsed.due, local - parsed.span.start.local, tzid, tz_map
            ).utc
    return deadlines


async def project_task_deadlines(
    session: AsyncSession, rows: list[Any], *, user_id: int, tzid: str
) -> list[Any]:
    """在今日筛选、分页和看板截断前校正源待办截止值，保留个人覆盖。"""
    series: dict[int, dict[str, datetime]] = {}
    result = rows.copy()
    for index, row in enumerate(rows):
        if not isinstance(row, OverlayOccurrenceOut) or row.component_type != "VTODO":
            continue
        if "due" in row.patch:
            # 纯日期补丁以 UTC 零点承载民用日期，与源索引中的本地零点含义不同。
            if row.is_all_day and row.due_utc is not None:
                local = row.due_utc.replace(tzinfo=ZoneInfo(tzid))
                result[index] = replace(row, due_utc=local.astimezone(UTC))
            continue
        if row.resource_id is not None and row.recurrence_id is not None:
            start = (
                row.instance_start
                if "dtstart" in row.patch and not row.is_all_day
                else _occurrence_local_start(row, tzid)
            )
            series.setdefault(row.resource_id, {})[row.recurrence_id] = start
    if not series:
        return result

    # 索引只含母件 DUE。只对本次授权范围内命中的重复待办批量取原文。
    stmt = (
        select(DavResource.id, DavResource.raw_data)
        .join(DavCollection, DavCollection.id == DavResource.collection_id)
        .where(
            DavResource.id.in_(series),
            DavCollection.user_id == user_id,
            DavResource.deleted_at.is_(None),
        )
    )
    sources = (await session.execute(stmt)).all()
    deadlines = await asyncio.to_thread(
        lambda: {rid: _task_deadlines(raw, series[rid], tzid) for rid, raw in sources}
    )

    for index, row in enumerate(result):
        if not isinstance(row, OverlayOccurrenceOut) or row.resource_id is None:
            continue
        by_instance = deadlines.get(row.resource_id)
        if by_instance and row.recurrence_id in by_instance and "due" not in row.patch:
            result[index] = replace(row, due_utc=by_instance[row.recurrence_id])
    return result


def _occurrence_item_dict(
    row: Any,
    projected: dict[int, dict[str, Any]],
    tag_map: dict[int, Any],
    collection_labels: dict[int, dict[str, Any]],
    *,
    default_tzid: str | None,
    all_day_as_date: bool,
) -> dict[str, Any]:
    rid = _row_resource_id(row)
    packed = None if rid is None else projected.get(rid)
    undated = row.instance_start is None
    overlay = getattr(row, "overlay", "none")
    overlay_hidden = bool(getattr(row, "overlay_hidden", overlay == "hide"))
    patch = getattr(row, "patch", None) or {}
    is_view = _is_overlay_view(row)
    if rid is None:
        ident: int | str = f"uid:{getattr(row, 'uid', '')}"
        uid = getattr(row, "uid", None)
        tags: list[str] = []
    else:
        ident = rid
        uid = None if packed is None else packed["uid"]
        tags = [tag.name for tag in tag_map.get(rid, [])]
    if is_view:
        summary = row.summary
        status = row.status
        location = row.location
        etag = row.view_etag
        due = _format_due(row.due_utc)
        priority = row.priority
        percent_complete = row.percent_complete
        if uid is None:
            uid = row.uid
    else:
        summary = None if packed is None else packed["summary"]
        status = None if packed is None else packed["status"]
        location = None if packed is None else packed["location"]
        etag = None if packed is None else packed["etag"]
        due = None if packed is None else _format_due(packed["due"])
        priority = None if packed is None else packed["priority"]
        percent_complete = None if packed is None else packed["percent_complete"]
    if packed is not None:
        time_type = _optional_time_type(packed["time_type"])
        is_all_day = packed["is_all_day"]
        tzid = packed["tzid"]
        is_recurring = packed["is_recurring"]
        has_alarms = packed["has_alarms"]
        collection_name = packed["collection_name"]
        collection_color = packed["collection_color"]
    else:
        time_type = _optional_time_type(patch.get("time_type")) if patch.get("time_type") else None
        is_all_day = time_type == "date"
        tzid = patch.get("tzid") if isinstance(patch.get("tzid"), str) else None
        is_recurring = bool(patch.get("rrule"))
        has_alarms = False
        labels = collection_labels.get(int(row.collection_id), {})
        collection_name = labels.get("name")
        collection_color = labels.get("color")
    if is_view and packed is not None:
        if "time_type" in patch:
            time_type = _optional_time_type(patch["time_type"])
            if time_type == "date":
                is_all_day = True
        if "tzid" in patch and isinstance(patch["tzid"], str):
            tzid = patch["tzid"]
        if "rrule" in patch:
            is_recurring = bool(patch["rrule"])
    instance_start = row.instance_start
    instance_end = row.instance_end
    due_value = row.due_utc if is_view else (None if packed is None else packed["due"])
    if all_day_as_date and is_all_day and not undated:
        local_start = _occurrence_local_start(row, default_tzid)
        duration_days = round((instance_end - instance_start).total_seconds() / 86_400)
        instance_start = local_start
        instance_end = local_start + timedelta(days=duration_days)
        if due_value is not None and row.recurrence_id is None:
            due_days = round((due_value - row.instance_start).total_seconds() / 86_400)
            due_value = local_start + timedelta(days=due_days)
        elif due_value is not None:
            if default_tzid is None:
                raise TypeError("Recurring all-day occurrence requires a default timezone")
            due_value = due_value.astimezone(ZoneInfo(default_tzid)).replace(tzinfo=None)
    return {
        "id": ident,
        "uid": uid,
        "collection_id": row.collection_id,
        "recurrence_id": row.recurrence_id,
        "instance_start": None
        if undated
        else _format_occurrence_time(instance_start, is_all_day and all_day_as_date),
        "instance_end": None
        if undated
        else _format_occurrence_time(instance_end, is_all_day and all_day_as_date),
        "summary": summary,
        "status": status,
        "tags": tags,
        "etag": etag,
        "location": location,
        "time_type": time_type,
        "is_all_day": bool(is_all_day),
        "tzid": tzid,
        "is_recurring": is_recurring,
        "has_alarms": has_alarms,
        "due": _format_occurrence_time(due_value, is_all_day and all_day_as_date)
        if due_value is not None
        else due,
        "priority": priority,
        "percent_complete": percent_complete,
        "collection_name": collection_name,
        "collection_color": collection_color,
        "undated": undated,
        "overlay": overlay,
        "overlay_hidden": overlay_hidden,
    }


def _occurrence_local_start(row: Any, default_tzid: str | None) -> datetime:
    """取 occurrence 的原始墙上时间；全天日期不从 UTC 查询键反推。"""
    local = getattr(row, "instance_start_local", None)
    if isinstance(local, datetime):
        return local
    instance_start = getattr(row, "instance_start", None)
    if not isinstance(instance_start, datetime):
        raise TypeError("Occurrence row must include a datetime instance_start")
    if default_tzid is None:
        raise TypeError("Occurrence row without local start requires a default timezone")
    return instance_start.astimezone(ZoneInfo(default_tzid)).replace(tzinfo=None)


def _format_occurrence_time(value: datetime, is_all_day: bool) -> str:
    """序列化 occurrence 时间；全天值用民用日期，定时值保留 ISO 时间戳。"""
    return value.date().isoformat() if is_all_day else value.isoformat()


def delete_write_response(
    result: PutResult | int, collection_id: int
) -> ResourceWriteOut | Response:
    if isinstance(result, int):
        return Response(status_code=204)
    return put_result_body(result, collection_id)
