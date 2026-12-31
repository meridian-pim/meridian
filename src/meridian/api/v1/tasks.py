"""VTODO REST：Today / Upcoming / All / Completed 视图，创建、PATCH、完成。"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, time, timedelta
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import JSONResponse

from meridian.api.deps import (
    ApiSession,
    ApiUser,
    User,
    assert_rest_token_scopes,
    require_rest_scopes,
    rest_token_scopes,
    rest_write_meta,
)
from meridian.api.schemas.common import (
    OverlayClearIn,
    OverlayOriginalOut,
    OverlayUndoIn,
    OverlayUndoOut,
    PageOut,
    ResourceWriteOut,
)
from meridian.api.schemas.events import CalendarWriteOut
from meridian.api.schemas.tasks import (
    CatalogEditIn,
    CatalogEntry,
    FolderCreateIn,
    PriorityBandIn,
    ProjectCatalog,
    ProjectCreateIn,
    ProjectOut,
    TaskCreateIn,
    TaskLinkOut,
    TaskLinkUpdateIn,
    TaskOccurrenceOut,
    TaskOrganizationOut,
    TaskOut,
    TaskPatchIn,
)
from meridian.api.v1._serializers import (
    delete_write_response,
    extract_patch_calendar_id,
    list_occurrence_page,
    optional_json_object,
    original_overlay_fields,
    parse_optional_temporal,
    parsed_overlay_add_body,
    parsed_resource_body,
    partial_from_dump,
    patch_project,
    project_task_deadlines,
    put_result_body,
    require_aware_dt,
    require_window,
    resolve_calendar_ids,
    scope_from,
    write_result_body,
)
from meridian.api.v1.typed_resources import (
    filter_pat_resources,
    lock_pat_calendar_target,
    rest_calendar_target,
)
from meridian.core.clock import get_clock
from meridian.core.errors import InvalidPayloadError, PermissionDeniedError
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import CollectionService
from meridian.domain.events.service import EventService
from meridian.domain.events.write import writable_calendar
from meridian.domain.overlay.apply import view_etag
from meridian.domain.overlay.service import OverlayService, decode_undo, encode_undo
from meridian.domain.tasks import organization
from meridian.domain.tasks.schemas import TaskFields
from meridian.domain.tasks.service import TaskService
from meridian.domain.tasks.write import TaskWriteService
from meridian.formats.ical.alarms import AlarmSpec

router = APIRouter(prefix="/tasks", tags=["tasks"])

TaskReadUser = Annotated[User, Depends(require_rest_scopes("host:tasks.read"))]
TaskWriteUser = Annotated[User, Depends(require_rest_scopes("host:tasks.write"))]
TaskDeleteUser = Annotated[User, Depends(require_rest_scopes("host:tasks.delete"))]


@router.get(
    "/{resource_id}/overlay/original",
    summary="读取待办覆盖层的原始字段",
    response_model=OverlayOriginalOut | None,
)
async def get_task_overlay_original(
    resource_id: str,
    request: Request,
    session: ApiSession,
    user: ApiUser,
    recurrence_id: str | None = None,
) -> OverlayOriginalOut | None:
    target = await rest_calendar_target(request, session, user.id, resource_id, "VTODO")
    if target.resource is None:
        return None
    view = await OverlayService().view_for_uid(session, user.id, target.collection_id, target.uid)
    fields = await asyncio.to_thread(
        original_overlay_fields,
        target.resource.raw_data,
        user.default_tzid,
        recurrence_id,
        view.rows,
    )
    fields["etag"] = view_etag(target.resource.etag, view.revision)
    return OverlayOriginalOut.model_validate(fields)


@router.get("/organization")
async def task_organization(session: ApiSession, user: ApiUser) -> TaskOrganizationOut:
    """读取个人项目与本地待办归属。"""
    projects, links = await organization.list_organization(session, user.id)
    return TaskOrganizationOut(
        projects=[ProjectOut(id=p.id, name=p.name) for p in projects],
        links=[
            TaskLinkOut(resource_id=rid, project_id=pid, parent_id=parent)
            for rid, pid, parent in links
        ],
    )


@router.get("/projects")
async def project_catalog(session: ApiSession, user: ApiUser) -> ProjectCatalog:
    """所有业务编辑器共用的个人目录，不返回任何日历或记录。"""
    revision, folders, projects = await organization.catalog(session, user.id)
    return ProjectCatalog(
        revision=revision,
        folders=[CatalogEntry(id=f.id, name=f.name, parent_id=f.parent_id) for f in folders],
        projects=[CatalogEntry(id=p.id, name=p.name, parent_id=p.folder_id) for p in projects],
    )


@router.post("/folders", status_code=204)
async def create_folder(session: ApiSession, user: ApiUser, body: FolderCreateIn) -> Response:
    """创建文件夹。"""
    await organization.edit_catalog(
        session,
        user.id,
        body.revision,
        folder=True,
        node=None,
        parent=body.parent_id,
        name=body.name,
    )
    return Response(status_code=204)


@router.patch("/folders/{node_id}", status_code=204)
async def edit_folder(
    session: ApiSession, user: ApiUser, node_id: int, body: CatalogEditIn
) -> Response:
    """移动或重命名文件夹。"""
    await organization.edit_catalog(
        session,
        user.id,
        body.revision,
        folder=True,
        node=node_id,
        parent=body.parent_id,
        name=body.name,
    )
    return Response(status_code=204)


@router.patch("/projects/{node_id}", status_code=204)
async def edit_project(
    session: ApiSession, user: ApiUser, node_id: int, body: CatalogEditIn
) -> Response:
    """移动或重命名项目。"""
    await organization.edit_catalog(
        session,
        user.id,
        body.revision,
        folder=False,
        node=node_id,
        parent=body.parent_id,
        name=body.name,
    )
    return Response(status_code=204)


@router.delete("/folders/{node_id}", status_code=204)
async def remove_folder(
    session: ApiSession, user: ApiUser, node_id: int, revision: str
) -> Response:
    """只删除空文件夹。"""
    await organization.delete_folder(session, user.id, node_id, revision)
    return Response(status_code=204)


@router.post("/projects", status_code=201)
async def create_task_project(
    body: ProjectCreateIn, session: ApiSession, user: ApiUser
) -> ProjectOut:
    """创建个人项目。"""
    project = await organization.create_project(
        session, user.id, body.name, body.folder_id, body.revision
    )
    return ProjectOut(id=project.id, name=project.name)


@router.patch("/{resource_id}/organization", status_code=204)
async def organize_task(
    resource_id: int, body: TaskLinkUpdateIn, session: ApiSession, user: ApiUser
) -> Response:
    """调整本地待办的项目和父项。"""
    if not 0 < resource_id <= 2**53 - 1:
        raise InvalidPayloadError("待办编号无效")
    await organization.organize_task(
        session,
        user.id,
        resource_id,
        body.model_dump(exclude_unset=True, include={"parent_id", "project_id"}),
        expected_project_id=body.expected_project_id
        if "expected_project_id" in body.model_fields_set
        else "unprovided",
        revision=body.resource_revision,
        parent_revision=body.parent_revision,
    )
    return Response(status_code=204)


_VIEWS = frozenset({"today", "upcoming", "all", "completed"})
_UNDATED_VIEWS = frozenset({"all", "completed", "today", "upcoming"})


def today_window(tzid: str) -> tuple[datetime, datetime]:
    start = get_clock().now_in(tzid).replace(hour=0, minute=0, second=0, microsecond=0)
    return start, start + timedelta(days=1)


def keep_today_occurrence(
    row: Any,
    packed: dict[str, Any] | None,
    *,
    today_start: datetime,
    today_end: datetime,
) -> bool:
    """今日视图：未完成逾期、与今日重叠、未完成无日期；已取消一律丢弃。"""
    overlay_status = getattr(row, "status", None)
    if overlay_status is not None:
        status = str(overlay_status or "").upper()
    else:
        status = ("" if packed is None else str(packed.get("status") or "")).upper()
    if status == "CANCELLED":
        return False
    overlay_pct = getattr(row, "percent_complete", None)
    packed_pct = None if packed is None else packed.get("percent_complete")
    percent = overlay_pct if overlay_pct is not None else packed_pct
    completed = status == "COMPLETED" or percent == 100
    due = getattr(row, "due_utc", None)
    if due is not None:
        if today_start <= due < today_end:
            return True
        if due < today_start:
            return not completed
    start = row.instance_start
    end = row.instance_end
    if start is None and end is None:
        return due is None and not completed
    inst_start = start if start is not None else today_start
    inst_end = end if end is not None else inst_start
    if inst_start == inst_end:
        in_today = today_start <= inst_start < today_end
    else:
        in_today = inst_start < today_end and inst_end > today_start
    if in_today:
        return True
    marker = start if start is not None and end is not None and start == end else end or start
    if due is None and marker is not None and marker < today_start:
        return not completed
    return False


def _task_window(
    view: str,
    start: datetime | None,
    end: datetime | None,
    tzid: str,
    *,
    past_window_days: int,
    future_window_days: int,
) -> tuple[datetime, datetime, frozenset[str] | None, str | None]:
    if view not in _VIEWS:
        raise InvalidPayloadError("非法 view", view=view)
    clock = get_clock()
    now = clock.now()
    if view == "today":
        today_start, today_end = today_window(tzid)
        default_start = today_start - timedelta(days=past_window_days)
        default_end = today_end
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
        default_start = now - timedelta(days=30)
        default_end = now + timedelta(days=future_window_days)
        extra_status = None
        exclude = None
    window_start = default_start if start is None else require_aware_dt("start", start)
    window_end = default_end if end is None else require_aware_dt("end", end)
    if start is not None and end is not None:
        window_start, window_end = require_window(start, end)
    elif window_end <= window_start:
        raise InvalidPayloadError("end 必须晚于 start")
    return window_start, window_end, exclude, extra_status


def _date_value(value: Any, *, tzid: str) -> date | None:
    """按列表显示语义把内部时间值转换成筛选用的民用日期。"""
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            return value.astimezone(ZoneInfo(tzid)).date()
        return value.date()
    if isinstance(value, date):
        return value
    return None


def _matches_date_range(value: date | None, after: date | None, before: date | None) -> bool:
    """匹配包含首尾日期的筛选范围；缺少目标日期时不匹配。"""
    if after is None and before is None:
        return True
    if value is None:
        return False
    return (after is None or value >= after) and (before is None or value <= before)


def _date_filter_window(
    start: datetime,
    end: datetime,
    *,
    start_after: date | None,
    start_before: date | None,
    due_after: date | None,
    due_before: date | None,
    tzid: str,
    past_window_days: int,
    future_window_days: int,
) -> tuple[datetime, datetime]:
    """按筛选日期扩展 occurrence 窗口；单边日期沿用全局 occurrence 展开跨度。"""
    lower = [value for value in (start_after, due_after) if value is not None]
    upper = [value for value in (start_before, due_before) if value is not None]
    if not lower and not upper:
        return start, end
    zone = ZoneInfo(tzid)
    if lower:
        window_start = datetime.combine(min(lower), time.min, tzinfo=zone)
    elif upper:
        window_start = datetime.combine(
            min(upper) - timedelta(days=past_window_days), time.min, tzinfo=zone
        )
    else:
        window_start = start
    if upper:
        window_end = datetime.combine(max(upper) + timedelta(days=1), time.min, tzinfo=zone)
    elif lower:
        window_end = datetime.combine(
            max(lower) + timedelta(days=future_window_days + 1), time.min, tzinfo=zone
        )
    else:
        window_end = end
    return min(start, window_start), max(end, window_end)


@router.get(
    "",
    summary="列出待办（展开实例）",
    response_model=PageOut[TaskOccurrenceOut],
)
async def list_tasks(
    request: Request,
    session: ApiSession,
    user: TaskReadUser,
    view: str = Query(default="all"),
    project_id: int | None = Query(default=None, gt=0, le=2**53 - 1),
    start: datetime | None = Query(default=None),
    end: datetime | None = Query(default=None),
    calendars: list[int] | None = Query(default=None),
    tags_any: list[str] | None = Query(default=None),
    tags_all: list[str] | None = Query(default=None),
    tags_not: list[str] | None = Query(default=None),
    q: str | None = Query(default=None),
    status: str | None = Query(default=None),
    start_after: date | None = Query(default=None, description="开始日期筛选下界（含）"),
    start_before: date | None = Query(default=None, description="开始日期筛选上界（含）"),
    due_after: date | None = Query(default=None, description="截止日期筛选下界（含）"),
    due_before: date | None = Query(default=None, description="截止日期筛选上界（含）"),
    include_completed: bool = Query(
        default=False, description="在 all 视图同时返回已完成的待办，供日历显示历史状态。"
    ),
    include_undated: bool | None = Query(
        default=None,
        description="显式包含或排除无日期待办；省略时沿用 view 的默认规则。",
    ),
    priority: list[PriorityBandIn] | None = Query(
        default=None,
        description=(
            "按优先级档位过滤，可重复。取值 high / medium / low / none。"
            "对应 iCalendar PRIORITY：high=1–4，medium=5，low=6–9；"
            "none 匹配未写入（NULL）以及 0（RFC 5545 未定义）。"
            "多值为 OR。省略本参数表示不过滤优先级。"
        ),
    ),
    limit: int | None = Query(default=None),
    cursor: str | None = Query(default=None),
) -> PageOut[TaskOccurrenceOut]:
    runtime: RuntimeSettings = request.state.runtime
    today_start, today_end = today_window(user.default_tzid)
    window_start, window_end, exclude, view_status = _task_window(
        view,
        start,
        end,
        user.default_tzid,
        past_window_days=runtime.occurrence.past_window_days,
        future_window_days=runtime.occurrence.future_window_days,
    )
    for name, lower, upper in (
        ("start", start_after, start_before),
        ("due", due_after, due_before),
    ):
        if lower is not None and upper is not None and lower > upper:
            raise InvalidPayloadError(f"{name}_after 不能晚于 {name}_before")
    window_start, window_end = _date_filter_window(
        window_start,
        window_end,
        start_after=start_after,
        start_before=start_before,
        due_after=due_after,
        due_before=due_before,
        tzid=user.default_tzid,
        past_window_days=runtime.occurrence.past_window_days,
        future_window_days=runtime.occurrence.future_window_days,
    )
    if project_id is not None and rest_token_scopes(request) is not None:
        raise PermissionDeniedError("个人项目需要 Web 会话")
    collection_ids = await resolve_calendar_ids(session, user, calendars, component="VTODO")
    if not collection_ids:
        return PageOut[TaskOccurrenceOut](items=[], next_cursor=None)
    occurrences = await TaskService(EventService(runtime)).list_occurrences(
        session,
        collection_ids,
        window_start,
        window_end,
        default_tzid=user.default_tzid,
        include_undated=(view in _UNDATED_VIEWS if include_undated is None else include_undated),
        include_resource_masters=view == "all" and start is None and end is None,
        user_id=user.id,
    )
    if project_id is not None:
        members = await organization.project_members(session, user.id, project_id)
        occurrences = [row for row in occurrences if row.resource_id in members]
    status_filter = status if status is not None else view_status
    has_date_filter = any(
        value is not None for value in (start_after, start_before, due_after, due_before)
    )

    def keep_task(row: Any, packed: dict[str, Any] | None) -> bool:
        if view == "today" and not keep_today_occurrence(
            row, packed, today_start=today_start, today_end=today_end
        ):
            return False
        if not has_date_filter:
            return True
        start_value = None
        if packed is None or packed.get("dtstart_local") is not None:
            start_value = (
                getattr(row, "instance_start_local", None)
                or (None if packed is None else packed.get("dtstart_local"))
                or (None if packed is None else packed.get("dtstart"))
            )
        due_value = (
            getattr(row, "due_utc", None)
            if hasattr(row, "overlay")
            else getattr(row, "due_utc", None) or (None if packed is None else packed.get("due"))
        )
        return _matches_date_range(
            _date_value(start_value, tzid=user.default_tzid),
            start_after,
            start_before,
        ) and _matches_date_range(
            _date_value(due_value, tzid=user.default_tzid),
            due_after,
            due_before,
        )

    occurrences = await filter_pat_resources(request, session, user.id, occurrences, "VTODO")
    occurrences = await project_task_deadlines(
        session, occurrences, user_id=user.id, tzid=user.default_tzid
    )
    return await list_occurrence_page(
        session,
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
        exclude_completed=view == "all" and status is None and not include_completed,
        priority=priority,
        item_model=TaskOccurrenceOut,
        include_resource_revision=rest_token_scopes(request) is None,
        # 列表项没有完成时间字段，完成视图按开始时间倒序作为默认时间顺序。
        descending=view == "completed",
        keep=keep_task if view == "today" or has_date_filter else None,
    )


@router.post("", summary="创建待办", status_code=201, response_model=ResourceWriteOut)
async def create_task(
    body: TaskCreateIn,
    request: Request,
    session: ApiSession,
    user: TaskWriteUser,
) -> ResourceWriteOut:
    if body.organization is not None:
        if rest_token_scopes(request) is not None:
            raise PermissionDeniedError("个人项目和父项需要 Web 会话")
        await writable_calendar(CollectionService(), session, user.id, body.calendar_id, "VTODO")
    completed = parse_optional_temporal(body.completed)
    if completed is not None and not isinstance(completed, datetime):
        raise InvalidPayloadError("completed 必须是 datetime")
    if rest_token_scopes(request) is not None:
        await writable_calendar(CollectionService(), session, user.id, body.calendar_id, "VTODO")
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
        reminder_minutes=body.reminder_minutes,
        alarms=None
        if body.alarms is None
        else [AlarmSpec(**alarm.model_dump()) for alarm in body.alarms],
    )
    result = await TaskWriteService(runtime).create(
        session,
        user.id,
        body.calendar_id,
        fields,
        rest_write_meta(request, user),
    )
    if body.organization is not None:
        await organization.organize_task(
            session,
            user.id,
            result.resource_id,
            body.organization.model_dump(exclude_unset=True, include={"parent_id", "project_id"}),
            revision=None,
            parent_revision=body.organization.parent_revision,
        )
    return put_result_body(result, body.calendar_id)


@router.get("/{resource_id}", summary="待办详情（主组件）", response_model=TaskOut)
async def get_task(
    resource_id: str,
    request: Request,
    session: ApiSession,
    user: TaskReadUser,
) -> TaskOut:
    target = await rest_calendar_target(request, session, user.id, resource_id, "VTODO")
    if target.resource is None:
        body = await parsed_overlay_add_body(session, target, user)
    else:
        body = await parsed_resource_body(session, target.resource, user)
    if isinstance(body, TaskOut):
        if target.resource is not None and rest_token_scopes(request) is None:
            body.project_id, body.project_revision = await organization.resource_project(
                session, user.id, target.resource
            )
        return body
    raise InvalidPayloadError("不是 VTODO", resource_id=resource_id)


@router.patch("/{resource_id}", summary="更新待办", response_model=CalendarWriteOut)
async def patch_task(
    resource_id: str,
    body: TaskPatchIn,
    request: Request,
    session: ApiSession,
    user: TaskWriteUser,
) -> CalendarWriteOut:
    target = await rest_calendar_target(request, session, user.id, resource_id, "VTODO")
    if rest_token_scopes(request) is not None:
        resource_id = str(target.public_id)
    data = body.model_dump(exclude_unset=True)
    dest_id = extract_patch_calendar_id(data, scope=body.scope)
    runtime: RuntimeSettings = request.state.runtime
    writer = TaskWriteService(runtime)
    moving = dest_id is not None and dest_id != target.collection_id
    if moving:
        assert_rest_token_scopes(request, "host:tasks.delete")
    await lock_pat_calendar_target(request, session, user.id, target, destination_id=dest_id)
    project_write = await patch_project(
        request, session, user.id, target, data, "VTODO", body.scope, moving
    )
    if project_write is not None:
        return project_write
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
    summary="删除待办",
    response_model=ResourceWriteOut,
    responses={204: {"description": "整条资源已进入回收站"}},
)
async def delete_task(
    resource_id: str,
    request: Request,
    session: ApiSession,
    user: TaskDeleteUser,
    scope: str | None = Query(default=None),
    recurrence_id: str | None = Query(default=None),
) -> ResourceWriteOut | Response:
    target = await rest_calendar_target(
        request, session, user.id, resource_id, "VTODO", for_write=True
    )
    if rest_token_scopes(request) is not None:
        resource_id = str(target.public_id)
    extra = await optional_json_object(request)
    edit_scope, rid = scope_from(scope, recurrence_id, extra)
    runtime: RuntimeSettings = request.state.runtime
    result = await TaskWriteService(runtime).delete(
        session,
        user.id,
        resource_id,
        rest_write_meta(request, user),
        scope=edit_scope,
        recurrence_id=rid,
    )
    return delete_write_response(result, target.collection_id)


@router.post(
    "/{resource_id}/complete",
    summary="将待办标为完成",
    response_model=CalendarWriteOut,
)
async def complete_task(
    resource_id: str,
    request: Request,
    session: ApiSession,
    user: TaskWriteUser,
    scope: str | None = Query(default=None),
    recurrence_id: str | None = Query(default=None),
) -> CalendarWriteOut:
    target = await rest_calendar_target(
        request, session, user.id, resource_id, "VTODO", for_write=True
    )
    if rest_token_scopes(request) is not None:
        resource_id = str(target.public_id)
    extra = await optional_json_object(request)
    edit_scope, rid = scope_from(scope, recurrence_id, extra)
    runtime: RuntimeSettings = request.state.runtime
    result = await TaskWriteService(runtime).complete(
        session,
        user.id,
        resource_id,
        rest_write_meta(request, user),
        scope=edit_scope,
        recurrence_id=rid,
    )
    return write_result_body(result, target.collection_id)


@router.post("/overlay/{overlay_id}/restore", summary="恢复隐藏项", response_model=OverlayUndoOut)
async def restore_hidden_task(
    overlay_id: int,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> OverlayUndoOut:
    snapshot = await OverlayService().restore_hidden(
        session, user.id, overlay_id, component_type="VTODO"
    )
    return OverlayUndoOut(undo_token=encode_undo(snapshot, request.app.state.settings.app_secret))


@router.post("/overlay/undo", summary="撤销覆盖层恢复", status_code=204)
async def undo_task_overlay(
    request: Request,
    session: ApiSession,
    user: ApiUser,
    body: OverlayUndoIn,
) -> Response:
    snapshot = decode_undo(body.undo_token, request.app.state.settings.app_secret)
    await OverlayService().undo_clear(session, user.id, snapshot, component_type="VTODO")
    return Response(status_code=204)


@router.post(
    "/{resource_id}/overlay/clear",
    summary="恢复覆盖层",
    response_model=OverlayUndoOut,
    responses={204: {"description": "兼容旧版清除"}},
)
async def clear_task_overlay(
    resource_id: str,
    request: Request,
    session: ApiSession,
    user: ApiUser,
    body: OverlayClearIn | None = None,
) -> Response:
    runtime: RuntimeSettings = request.state.runtime
    body = body or OverlayClearIn()
    snapshot = await TaskWriteService(runtime).clear_overlay(
        session,
        user.id,
        resource_id,
        rest_write_meta(request, user),
        scope=body.scope,
        recurrence_id=body.recurrence_id,
        fields=body.fields,
    )
    if snapshot is None:
        return Response(status_code=204)
    return JSONResponse(
        {"undo_token": encode_undo(snapshot, request.app.state.settings.app_secret)}
    )
