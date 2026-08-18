"""VTODO REST：Today / Upcoming / All / Completed 视图，创建、PATCH、完成。"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, Query, Request, Response

from meridian.api.deps import ApiSession, ApiUser, rest_write_meta
from meridian.api.schemas import PageOut, TaskCreateIn, TaskPatchIn
from meridian.api.v1.events import (
    delete_write_response,
    list_occurrence_page,
    optional_json_object,
    parse_optional_temporal,
    parsed_resource_body,
    partial_from_dump,
    put_result_body,
    require_aware_dt,
    require_window,
    resolve_calendar_ids,
    scope_from,
    today_window,
    write_result_body,
)
from meridian.api.v1.typed_resources import load_typed_resource
from meridian.core.clock import get_clock
from meridian.core.errors import InvalidPayloadError
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.events.service import EventService
from meridian.domain.tasks.schemas import TaskFields
from meridian.domain.tasks.service import TaskService
from meridian.domain.tasks.write import TaskWriteService

router = APIRouter(prefix="/tasks", tags=["tasks"])

_VIEWS = frozenset({"today", "upcoming", "all", "completed"})


def _task_window(
    view: str,
    start: datetime | None,
    end: datetime | None,
    tzid: str,
) -> tuple[datetime, datetime, frozenset[str] | None, str | None]:
    if view not in _VIEWS:
        raise InvalidPayloadError("非法 view", view=view)
    clock = get_clock()
    now = clock.now()
    if view == "today":
        default_start, default_end = today_window(tzid)
        extra_status = None
        exclude: frozenset[str] | None = None
    elif view == "upcoming":
        default_start, default_end = now, now + timedelta(days=90)
        extra_status = None
        exclude = frozenset({"COMPLETED"})
    elif view == "completed":
        default_start, default_end = now - timedelta(days=365), now + timedelta(days=365)
        extra_status = "COMPLETED"
        exclude = None
    else:
        default_start, default_end = now - timedelta(days=30), now + timedelta(days=180)
        extra_status = None
        exclude = None
    window_start = default_start if start is None else require_aware_dt("start", start)
    window_end = default_end if end is None else require_aware_dt("end", end)
    if start is not None and end is not None:
        window_start, window_end = require_window(start, end)
    elif window_end <= window_start:
        raise InvalidPayloadError("end 必须晚于 start")
    return window_start, window_end, exclude, extra_status


@router.get("", summary="列出待办（展开实例）", response_model=PageOut)
async def list_tasks(
    request: Request,
    session: ApiSession,
    user: ApiUser,
    view: str = Query(default="all"),
    start: datetime | None = Query(default=None),
    end: datetime | None = Query(default=None),
    calendars: list[int] | None = Query(default=None),
    tags_any: list[str] | None = Query(default=None),
    tags_all: list[str] | None = Query(default=None),
    tags_not: list[str] | None = Query(default=None),
    q: str | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int | None = Query(default=None),
    cursor: str | None = Query(default=None),
) -> PageOut:
    window_start, window_end, exclude, view_status = _task_window(
        view, start, end, user.default_tzid
    )
    collection_ids = await resolve_calendar_ids(session, user, calendars, component="VTODO")
    if not collection_ids:
        return PageOut(items=[], next_cursor=None)
    runtime: RuntimeSettings = request.state.runtime
    occurrences = await TaskService(EventService(runtime)).list_occurrences(
        session,
        collection_ids,
        window_start,
        window_end,
        default_tzid=user.default_tzid,
    )
    status_filter = status if status is not None else view_status
    return await list_occurrence_page(
        session,
        request,
        user,
        occurrences,
        tags_any=tags_any,
        tags_all=tags_all,
        tags_not=tags_not,
        q=q,
        status=status_filter,
        limit=limit,
        cursor=cursor,
        exclude_statuses=exclude,
    )


@router.post("", summary="创建待办", status_code=201)
async def create_task(
    body: TaskCreateIn,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> dict[str, Any]:
    completed = parse_optional_temporal(body.completed)
    if completed is not None and not isinstance(completed, datetime):
        raise InvalidPayloadError("completed 必须是 datetime")
    runtime: RuntimeSettings = request.state.runtime
    fields = TaskFields(
        summary=body.summary,
        time_type=body.time_type,
        dtstart=parse_optional_temporal(body.dtstart),
        due=parse_optional_temporal(body.due),
        tzid=body.tzid,
        description=body.description,
        location=body.location,
        status=body.status,
        classification=body.classification,
        rrule=body.rrule,
        categories=list(body.categories),
        percent_complete=body.percent_complete,
        completed=completed,
        priority=body.priority,
    )
    result = await TaskWriteService(runtime).create(
        session,
        user.id,
        body.calendar_id,
        fields,
        rest_write_meta(request, user),
    )
    return put_result_body(result, body.calendar_id)


@router.get("/{resource_id}", summary="待办详情（主组件）")
async def get_task(
    resource_id: str,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> dict[str, Any]:
    resource = await load_typed_resource(session, request, user, "task", resource_id)
    return await parsed_resource_body(session, resource, user)


@router.patch("/{resource_id}", summary="更新待办")
async def patch_task(
    resource_id: str,
    body: TaskPatchIn,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> dict[str, Any]:
    resource = await load_typed_resource(session, request, user, "task", resource_id)
    data = body.model_dump(exclude_unset=True)
    data.pop("scope", None)
    data.pop("recurrence_id", None)
    runtime: RuntimeSettings = request.state.runtime
    result = await TaskWriteService(runtime).update(
        session,
        user.id,
        resource.id,
        partial_from_dump(data),
        rest_write_meta(request, user),
        scope=body.scope,
        recurrence_id=body.recurrence_id,
    )
    return write_result_body(result, resource.collection_id)


@router.delete("/{resource_id}", summary="删除待办")
async def delete_task(
    resource_id: str,
    request: Request,
    session: ApiSession,
    user: ApiUser,
    scope: str | None = Query(default=None),
    recurrence_id: str | None = Query(default=None),
) -> Response:
    resource = await load_typed_resource(session, request, user, "task", resource_id)
    extra = await optional_json_object(request)
    edit_scope, rid = scope_from(scope, recurrence_id, extra)
    runtime: RuntimeSettings = request.state.runtime
    result = await TaskWriteService(runtime).delete(
        session,
        user.id,
        resource.id,
        rest_write_meta(request, user),
        scope=edit_scope,
        recurrence_id=rid,
    )
    return delete_write_response(result, resource.collection_id)


@router.post("/{resource_id}/complete", summary="将待办标为完成")
async def complete_task(
    resource_id: str,
    request: Request,
    session: ApiSession,
    user: ApiUser,
    scope: str | None = Query(default=None),
    recurrence_id: str | None = Query(default=None),
) -> dict[str, Any]:
    resource = await load_typed_resource(session, request, user, "task", resource_id)
    extra = await optional_json_object(request)
    edit_scope, rid = scope_from(scope, recurrence_id, extra)
    runtime: RuntimeSettings = request.state.runtime
    result = await TaskWriteService(runtime).complete(
        session,
        user.id,
        resource.id,
        rest_write_meta(request, user),
        scope=edit_scope,
        recurrence_id=rid,
    )
    return write_result_body(result, resource.collection_id)
