"""VEVENT REST：列表展开实例、创建、PATCH、重复范围、occurrences。"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response

from meridian.api.deps import (
    ApiSession,
    ApiUser,
    User,
    assert_rest_token_scopes,
    require_rest_scopes,
    rest_token_scopes,
    rest_write_meta,
)
from meridian.api.schemas.common import OverlayClearIn, PageOut, ResourceWriteOut
from meridian.api.schemas.events import (
    CalendarWriteOut,
    EventCreateIn,
    EventOccurrenceOut,
    EventOut,
    EventPatchIn,
)
from meridian.api.schemas.tasks import PriorityBandIn
from meridian.api.v1._serializers import (
    delete_write_response,
    extract_patch_calendar_id,
    list_occurrence_page,
    optional_json_object,
    parse_json_temporal,
    parse_optional_temporal,
    parsed_overlay_add_body,
    parsed_resource_body,
    partial_from_dump,
    put_result_body,
    require_window,
    resolve_calendar_ids,
    scope_from,
    write_result_body,
)
from meridian.api.v1.typed_resources import (
    filter_pat_resources,
    load_typed_resource,
    lock_pat_calendar_target,
    rest_calendar_target,
)
from meridian.core.errors import InvalidPayloadError
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import CollectionService
from meridian.domain.events.schemas import EventFields
from meridian.domain.events.service import EventService
from meridian.domain.events.write import EventWriteService, writable_calendar
from meridian.formats.ical.alarms import AlarmSpec

router = APIRouter(prefix="/events", tags=["events"])

CalendarReadUser = Annotated[User, Depends(require_rest_scopes("host:calendar.read"))]
CalendarWriteUser = Annotated[User, Depends(require_rest_scopes("host:calendar.write"))]
CalendarDeleteUser = Annotated[User, Depends(require_rest_scopes("host:calendar.delete"))]
CalendarCopyUser = Annotated[
    User, Depends(require_rest_scopes("host:calendar.read", "host:calendar.write"))
]


@router.get(
    "",
    summary="列出展开后的事件实例",
    response_model=PageOut[EventOccurrenceOut],
)
async def list_events(
    request: Request,
    session: ApiSession,
    user: CalendarReadUser,
    start: datetime = Query(..., description="窗口起点（含）"),
    end: datetime = Query(..., description="窗口终点（不含）"),
    calendars: list[int] | None = Query(default=None),
    tags_any: list[str] | None = Query(default=None),
    tags_all: list[str] | None = Query(default=None),
    tags_not: list[str] | None = Query(default=None),
    q: str | None = Query(default=None),
    status: str | None = Query(default=None),
    priority: list[PriorityBandIn] | None = Query(default=None),
    limit: int | None = Query(default=None),
    cursor: str | None = Query(default=None),
) -> PageOut[EventOccurrenceOut]:
    start_at, end_at = require_window(start, end)
    collection_ids = await resolve_calendar_ids(session, user, calendars, component="VEVENT")
    if not collection_ids:
        return PageOut[EventOccurrenceOut](items=[], next_cursor=None)
    runtime: RuntimeSettings = request.state.runtime
    occurrences = await EventService(runtime).list_occurrence_views(
        session,
        user.id,
        collection_ids,
        start_at,
        end_at,
        component_type="VEVENT",
        default_tzid=user.default_tzid,
    )
    occurrences = await filter_pat_resources(request, session, user.id, occurrences, "VEVENT")
    return await list_occurrence_page(
        session,
        user,
        occurrences,
        tags_any=tags_any,
        tags_all=tags_all,
        tags_not=tags_not,
        q=q,
        status=status,
        limit=limit,
        cursor=cursor,
        priority=priority,
        item_model=EventOccurrenceOut,
    )


@router.post("", summary="创建事件", status_code=201, response_model=ResourceWriteOut)
async def create_event(
    body: EventCreateIn,
    request: Request,
    session: ApiSession,
    user: CalendarWriteUser,
) -> ResourceWriteOut:
    if rest_token_scopes(request) is not None:
        await writable_calendar(CollectionService(), session, user.id, body.calendar_id, "VEVENT")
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
        reminder_minutes=body.reminder_minutes,
        alarms=None
        if body.alarms is None
        else [AlarmSpec(**alarm.model_dump()) for alarm in body.alarms],
        priority=body.priority,
    )
    result = await EventWriteService(runtime).create(
        session,
        user.id,
        body.calendar_id,
        fields,
        rest_write_meta(request, user),
    )
    return put_result_body(result, body.calendar_id)


@router.get(
    "/{resource_id}/occurrences",
    summary="单个事件的展开实例",
    response_model=PageOut[EventOccurrenceOut],
)
async def list_event_occurrences(
    resource_id: str,
    request: Request,
    session: ApiSession,
    user: CalendarReadUser,
    start: datetime = Query(..., description="窗口起点（含）"),
    end: datetime = Query(..., description="窗口终点（不含）"),
    limit: int | None = Query(default=None),
    cursor: str | None = Query(default=None),
) -> PageOut[EventOccurrenceOut]:
    start_at, end_at = require_window(start, end)
    target = await rest_calendar_target(request, session, user.id, resource_id, "VEVENT")
    runtime: RuntimeSettings = request.state.runtime
    occurrences = await EventService(runtime).list_occurrence_views(
        session,
        user.id,
        [target.collection_id],
        start_at,
        end_at,
        component_type="VEVENT",
        default_tzid=user.default_tzid,
    )
    if rest_token_scopes(request) is None:
        mine = [row for row in occurrences if row.uid == target.uid]
    else:
        target_id = None if target.resource is None else target.resource.id
        mine = [
            row for row in occurrences if row.uid == target.uid and row.resource_id == target_id
        ]
    return await list_occurrence_page(
        session,
        user,
        mine,
        tags_any=None,
        tags_all=None,
        tags_not=None,
        q=None,
        status=None,
        limit=limit,
        cursor=cursor,
        item_model=EventOccurrenceOut,
    )


@router.get("/{resource_id}", summary="事件详情（主组件）", response_model=EventOut)
async def get_event(
    resource_id: str,
    request: Request,
    session: ApiSession,
    user: CalendarReadUser,
) -> EventOut:
    target = await rest_calendar_target(request, session, user.id, resource_id, "VEVENT")
    if target.resource is None:
        body = await parsed_overlay_add_body(session, target, user)
    else:
        body = await parsed_resource_body(session, target.resource, user)
    if isinstance(body, EventOut):
        return body
    raise InvalidPayloadError("不是 VEVENT", resource_id=resource_id)


@router.patch("/{resource_id}", summary="更新事件", response_model=CalendarWriteOut)
async def patch_event(
    resource_id: str,
    body: EventPatchIn,
    request: Request,
    session: ApiSession,
    user: CalendarWriteUser,
) -> CalendarWriteOut:
    target = await rest_calendar_target(request, session, user.id, resource_id, "VEVENT")
    if rest_token_scopes(request) is not None:
        resource_id = str(target.public_id)
    data = body.model_dump(exclude_unset=True)
    dest_id = extract_patch_calendar_id(data, scope=body.scope)
    runtime: RuntimeSettings = request.state.runtime
    writer = EventWriteService(runtime)
    moving = dest_id is not None and dest_id != target.collection_id
    if moving:
        assert_rest_token_scopes(request, "host:calendar.delete")
    await lock_pat_calendar_target(request, session, user.id, target, destination_id=dest_id)
    result = None
    if data or not moving:
        result = await writer.update(
            session,
            user.id,
            resource_id,
            partial_from_dump(data),
            rest_write_meta(request, user),
            scope=body.scope,
            recurrence_id=body.recurrence_id,
        )
    if dest_id is not None and dest_id != target.collection_id:
        result = await writer.move(
            session,
            user.id,
            resource_id,
            dest_id,
            rest_write_meta(request, user),
        )
        return write_result_body(result, dest_id)
    if result is None:
        raise InvalidPayloadError("没有可更新的字段")
    return write_result_body(result, target.collection_id)


@router.delete(
    "/{resource_id}",
    summary="删除事件",
    response_model=ResourceWriteOut,
    responses={204: {"description": "整条资源已进入回收站"}},
)
async def delete_event(
    resource_id: str,
    request: Request,
    session: ApiSession,
    user: CalendarDeleteUser,
    scope: str | None = Query(default=None),
    recurrence_id: str | None = Query(default=None),
) -> ResourceWriteOut | Response:
    target = await rest_calendar_target(
        request, session, user.id, resource_id, "VEVENT", for_write=True
    )
    if rest_token_scopes(request) is not None:
        resource_id = str(target.public_id)
    extra = await optional_json_object(request)
    edit_scope, rid = scope_from(scope, recurrence_id, extra)
    runtime: RuntimeSettings = request.state.runtime
    result = await EventWriteService(runtime).delete(
        session,
        user.id,
        resource_id,
        rest_write_meta(request, user),
        scope=edit_scope,
        recurrence_id=rid,
    )
    return delete_write_response(result, target.collection_id)


@router.post(
    "/{resource_id}/copy",
    summary="复制",
    status_code=201,
    response_model=ResourceWriteOut,
)
async def copy_event(
    resource_id: str,
    request: Request,
    session: ApiSession,
    user: CalendarCopyUser,
    to: int = Query(..., description="目标日历 id"),
) -> ResourceWriteOut:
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


@router.post(
    "/{resource_id}/overlay/clear",
    summary="清除该 UID 上的覆盖层（含取消隐藏与 overlay-add）",
    status_code=204,
)
async def clear_event_overlay(
    resource_id: str,
    request: Request,
    session: ApiSession,
    user: ApiUser,
    body: OverlayClearIn | None = None,
) -> Response:
    del body
    runtime: RuntimeSettings = request.state.runtime
    await EventWriteService(runtime).clear_overlay(
        session,
        user.id,
        resource_id,
        rest_write_meta(request, user),
    )
    return Response(status_code=204)
