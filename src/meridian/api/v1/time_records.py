"""工时记录 REST。sidecar，不用 If-Match。"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Path, Query, Request
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm.attributes import flag_modified

from meridian.api.deps import (
    ApiSession,
    ApiUser,
    User,
    require_rest_scopes,
    resource_service,
    rest_token_scopes,
)
from meridian.api.pagination import clamp_limit, decode_cursor, encode_cursor
from meridian.api.schemas.common import PageOut
from meridian.api.schemas.time_records import (
    CalendarTimeRecordOut,
    LinkedTimerAction,
    LinkedTimerOut,
    LinkedTimerReceipt,
    TimerActionIn,
    TimerConflictsOut,
    TimerDecisionIn,
    TimeRecordCreateIn,
    TimeRecordOut,
    TimeRecordPatchIn,
    TimeRecordSummaryOut,
    TimerResolutionOut,
)
from meridian.core.clock import get_clock
from meridian.core.errors import (
    ConflictError,
    InvalidPayloadError,
    NotFoundError,
    PermissionDeniedError,
)
from meridian.db.models.calendar_overlay import CalendarOverlay
from meridian.db.models.collection import DavCollection
from meridian.db.models.resource import DavResource
from meridian.db.models.time_record import TimeRecord
from meridian.domain.tasks.organization import require_project
from meridian.domain.time_records.service import UNSET, TimeRecordService
from meridian.plugins.timer import (
    change_linked_timer,
    decide_timer_conflict,
    get_linked_timer,
    list_timer_conflicts,
)

router = APIRouter(prefix="/time-records", tags=["time-records"])

TimeReadUser = Annotated[User, Depends(require_rest_scopes("host:time.read"))]
CalendarTimeUser = Annotated[
    User, Depends(require_rest_scopes("host:time.read", "host:calendar.read", "host:tasks.read"))
]
TimeWriteUser = Annotated[User, Depends(require_rest_scopes("host:time.write"))]
TimeEditUser = Annotated[User, Depends(require_rest_scopes("host:time.read", "host:time.write"))]
TimeDeleteUser = Annotated[User, Depends(require_rest_scopes("host:time.delete"))]


def _component(value: str | None) -> Literal["VEVENT", "VTODO"] | None:
    if value == "VEVENT":
        return "VEVENT"
    if value == "VTODO":
        return "VTODO"
    return None


def _polarity(value: str | None) -> Literal["longer", "shorter"] | None:
    if value == "longer":
        return "longer"
    if value == "shorter":
        return "shorter"
    return None


_LINK_SCOPES = {"VEVENT": "host:calendar.read", "VTODO": "host:tasks.read"}


async def _require_link_access(
    request: Request,
    session: ApiSession,
    user_id: int,
    resource_id: int | None,
    *,
    include_deleted: bool = False,
) -> None:
    scopes = rest_token_scopes(request)
    if scopes is None or resource_id is None:
        return
    if not any(scope in scopes for scope in _LINK_SCOPES.values()):
        raise PermissionDeniedError("关联工时记录需要读取日程或待办的权限")
    resource = await resource_service(request).get_owned(
        session, user_id, resource_id, include_deleted=include_deleted
    )
    if not include_deleted:
        # 绑定前稳定资源类型，防止并发替换后把另一权限域的内容写入快照。
        stmt = (
            select(DavResource)
            .where(
                DavResource.id == resource.id,
                DavResource.collection_id == resource.collection_id,
                DavResource.generation == resource.generation,
                DavResource.uid == resource.uid,
                DavResource.deleted_at.is_(None),
            )
            .with_for_update(read=True, nowait=True)
            .execution_options(populate_existing=True)
        )
        try:
            locked = await session.scalar(stmt)
        except DBAPIError as exc:
            if getattr(exc.orig, "sqlstate", None) != "55P03":
                raise
            raise ConflictError("关联资源正被其他操作修改，请重试") from exc
        if locked is None:
            raise NotFoundError("关联的事件或待办不存在", resource_id=resource_id)
        resource = locked
    if _LINK_SCOPES.get(resource.component_type) not in scopes or (
        (resource.generated_kind is not None or resource.generated_from_id is not None)
        and "host:contacts.read" not in scopes
    ):
        raise NotFoundError("关联的事件或待办不存在", resource_id=resource_id)


async def _visible_event_links(
    request: Request,
    session: ApiSession,
    user_id: int,
    event_ids: Iterable[int | None],
) -> set[int] | None:
    scopes = rest_token_scopes(request)
    if scopes is None or "host:contacts.read" in scopes:
        return None
    ids = {event_id for event_id in event_ids if event_id is not None}
    if not ids or "host:calendar.read" not in scopes:
        return set()
    # 工时快照在源记录硬删后仍存在，因此无法核实来源的快照按不可见处理。
    stmt = (
        select(DavResource.id)
        .join(DavCollection, DavCollection.id == DavResource.collection_id)
        .where(
            DavResource.id.in_(ids),
            DavCollection.user_id == user_id,
            DavResource.component_type == "VEVENT",
            DavResource.generated_kind.is_(None),
            DavResource.generated_from_id.is_(None),
        )
    )
    return set((await session.scalars(stmt)).all())


def _link_visible(
    scopes: frozenset[str] | None,
    visible_event_links: set[int] | None,
    component: str | None,
    resource_id: int | None,
) -> bool:
    if scopes is None:
        return True
    if component is None:
        return resource_id is None
    return _LINK_SCOPES.get(component) in scopes and (
        component != "VEVENT" or visible_event_links is None or resource_id in visible_event_links
    )


async def _serialize_records(
    request: Request,
    session: ApiSession,
    user_id: int,
    rows: list[TimeRecord],
) -> list[TimeRecordOut]:
    scopes = rest_token_scopes(request)
    visible_event_links = await _visible_event_links(
        request,
        session,
        user_id,
        (row.linked_resource_id for row in rows if row.linked_component_type == "VEVENT"),
    )
    return [
        _out(
            row,
            web=scopes is None,
            show_link=_link_visible(
                scopes, visible_event_links, row.linked_component_type, row.linked_resource_id
            ),
        )
        for row in rows
    ]


async def _require_existing_link_access(
    request: Request, session: ApiSession, user_id: int, record_id: int
) -> None:
    scopes = rest_token_scopes(request)
    if scopes is None:
        return
    stmt = (
        select(TimeRecord)
        .where(TimeRecord.id == record_id, TimeRecord.user_id == user_id)
        .with_for_update()
    )
    row = await session.scalar(stmt)
    if row is None:
        raise NotFoundError("工时记录不存在", record_id=record_id)
    visible = await _visible_event_links(request, session, user_id, [row.linked_resource_id])
    if not _link_visible(scopes, visible, row.linked_component_type, row.linked_resource_id):
        raise PermissionDeniedError("修改工时关联需要读取原关联资源的权限")


def _out(row: TimeRecord, *, show_link: bool, web: bool) -> TimeRecordOut:
    return TimeRecordOut(
        id=row.id,
        project_id=row.project_id if web else None,
        project_version=row.project_version if web else None,
        description=row.description,
        paused=row.paused,
        timer_version=row.timer_version,
        started_at=row.started_at,
        ended_at=row.ended_at,
        linked_resource_id=row.linked_resource_id if show_link else None,
        linked_component_type=_component(row.linked_component_type) if show_link else None,
        linked_summary=row.linked_summary if show_link else None,
        planned_end_at=row.planned_end_at if show_link else None,
        goal_polarity=_polarity(row.goal_polarity),
        target_ended_at=row.target_ended_at,
        reminded_at=row.reminded_at if show_link else None,
        overrun_reminded_at=row.overrun_reminded_at if show_link else None,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _cursor_mark(payload: dict[str, Any] | None) -> tuple[datetime, int] | None:
    if payload is None:
        return None
    try:
        return datetime.fromisoformat(str(payload["started_at"])), int(payload["id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise InvalidPayloadError("非法 cursor") from exc


async def _record_page(
    session: ApiSession,
    user_id: int,
    start: datetime | None,
    end: datetime | None,
    linked_resource_id: int | None,
    limit: int | None,
    cursor: str | None,
    *,
    running_until: datetime | None = None,
    project_id: int | None = None,
) -> tuple[list[TimeRecord], str | None]:
    page_size = clamp_limit(limit)
    mark = _cursor_mark(decode_cursor(cursor))
    rows = await TimeRecordService().list_page(
        session,
        user_id,
        start=start,
        end=end,
        linked_resource_id=linked_resource_id,
        before_started_at=mark[0] if mark else None,
        before_id=mark[1] if mark else None,
        limit=page_size + 1,
        running_until=running_until,
        project_id=project_id,
    )
    extra = rows[: page_size + 1]
    page = extra[:page_size]
    next_cursor = None
    if len(extra) > page_size and page:
        last = page[-1]
        next_cursor = encode_cursor({"started_at": last.started_at.isoformat(), "id": last.id})
    return page, next_cursor


@router.get("/linked-timer", summary="本人当前联动")
async def linked_timer(session: ApiSession, user: ApiUser) -> LinkedTimerOut | None:
    """网页本人查看，原生并行段不参与选择。"""
    return await get_linked_timer(session, user.id)


@router.post("/linked-timer", summary="本人确认交接或操作联动")
async def change_link(
    session: ApiSession, user: ApiUser, body: LinkedTimerAction
) -> LinkedTimerReceipt:
    """仅限本人网页会话。"""
    return await change_linked_timer(session, user.id, body)


@router.get("/conflicts", summary="本人联动计时冲突")
async def timer_conflicts(
    session: ApiSession,
    user: ApiUser,
    after: str = Query("0", pattern=r"^[0-9]{1,19}$"),
    resolved: bool = False,
) -> TimerConflictsOut:
    """仅限网页会话。"""
    if int(after) >= 2**63:
        raise InvalidPayloadError("计时冲突游标超出范围")
    return await list_timer_conflicts(session, user.id, int(after), resolved)


@router.post("/conflicts/{conflict_id}", summary="本人处理联动计时冲突")
async def resolve_timer_conflict(
    session: ApiSession,
    user: ApiUser,
    conflict_id: Annotated[str, Path(pattern=r"^[1-9][0-9]{0,18}$")],
    body: TimerDecisionIn,
) -> TimerResolutionOut:
    """拒绝 PAT。声明式选择不接受新任务、设备或时间。"""
    if int(conflict_id) >= 2**63:
        raise NotFoundError("计时冲突不存在")
    return await decide_timer_conflict(session, user.id, int(conflict_id), body)


@router.get("/calendar", summary="日历总览的实际工时")
async def list_calendar_time_records(
    request: Request,
    session: ApiSession,
    user: CalendarTimeUser,
    start: datetime,
    end: datetime,
    include_hidden: bool = Query(default=False),
    limit: int | None = Query(default=None),
    cursor: str | None = Query(default=None),
    project_id: int | None = Query(None, gt=0, le=2**53 - 1),
) -> PageOut[CalendarTimeRecordOut]:
    """按工时窗口分页，再批量核对关联源。计划可以在别的日期或日历。"""
    if project_id is not None and rest_token_scopes(request) is not None:
        raise PermissionDeniedError("个人项目需要 Web 会话")
    page, next_cursor = await _record_page(
        session,
        user.id,
        start,
        end,
        None,
        limit,
        cursor,
        running_until=get_clock().now(),
        project_id=project_id,
    )
    ids = {row.linked_resource_id for row in page if row.linked_resource_id is not None}
    # 隐藏行的键是账号、集合和 UID，订阅刷新后 resource_id 可能已经失效。
    # 工时只关联资源，没有实例键。某实例被隐藏时也不默认展开系列快照。
    hidden = (
        select(CalendarOverlay.id)
        .where(
            CalendarOverlay.user_id == user.id,
            CalendarOverlay.collection_id == DavResource.collection_id,
            CalendarOverlay.uid == DavResource.uid,
            CalendarOverlay.kind == "hide",
        )
        .exists()
    )
    stmt = (
        select(DavResource.id, DavResource.component_type, DavResource.collection_id, hidden)
        .join(DavCollection, DavCollection.id == DavResource.collection_id)
        .where(
            DavResource.id.in_(ids),
            DavResource.deleted_at.is_(None),
            DavCollection.user_id == user.id,
            DavCollection.deleted_at.is_(None),
            DavCollection.type == "calendar",
        )
    )
    scopes = rest_token_scopes(request)
    if scopes is not None and "host:contacts.read" not in scopes:
        stmt = stmt.where(
            DavResource.generated_kind.is_(None), DavResource.generated_from_id.is_(None)
        )
    sources = (
        {
            rid: (component, collection, is_hidden)
            for rid, component, collection, is_hidden in (await session.execute(stmt)).all()
        }
        if ids
        else {}
    )
    items: list[CalendarTimeRecordOut] = []
    for row in page:
        link = row.linked_resource_id
        collection_id = None
        source_hidden = False
        if link is not None:
            source = sources.get(link)
            if source is None or source[0] != row.linked_component_type:
                continue
            _, collection_id, source_hidden = source
            if source_hidden and not include_hidden:
                continue
        elif row.linked_component_type or row.linked_summary:
            # 原计划硬删后只保留历史快照，不能据此断定工时属于个人独立记录。
            continue
        items.append(
            CalendarTimeRecordOut(
                **_out(row, show_link=True, web=rest_token_scopes(request) is None).model_dump(),
                linked_collection_id=collection_id,
                linked_hidden=source_hidden,
            )
        )
    return PageOut(items=items, next_cursor=next_cursor)


@router.get("", summary="列出工时记录", response_model=PageOut[TimeRecordOut])
async def list_time_records(
    request: Request,
    session: ApiSession,
    user: TimeReadUser,
    start: datetime | None = Query(default=None),
    end: datetime | None = Query(default=None),
    linked_resource_id: int | None = Query(default=None),
    limit: int | None = Query(default=None),
    cursor: str | None = Query(default=None),
    project_id: int | None = Query(None, gt=0, le=2**53 - 1),
) -> PageOut[TimeRecordOut]:
    if project_id is not None and rest_token_scopes(request) is not None:
        raise PermissionDeniedError("个人项目需要 Web 会话")
    await _require_link_access(request, session, user.id, linked_resource_id, include_deleted=True)
    page, next_cursor = await _record_page(
        session, user.id, start, end, linked_resource_id, limit, cursor, project_id=project_id
    )
    return PageOut(
        items=await _serialize_records(request, session, user.id, page), next_cursor=next_cursor
    )


@router.get("/running", summary="正在计时的记录", response_model=list[TimeRecordOut])
async def list_running_time_records(
    request: Request, session: ApiSession, user: TimeReadUser
) -> list[TimeRecordOut]:
    rows = await TimeRecordService().list_running(session, user.id)
    return await _serialize_records(request, session, user.id, rows)


@router.get("/summary", summary="窗口内聚合", response_model=TimeRecordSummaryOut)
async def summarize_time_records(
    request: Request,
    session: ApiSession,
    user: TimeReadUser,
    start: datetime = Query(...),
    end: datetime = Query(...),
    project_id: int | None = Query(None, gt=0, le=2**53 - 1),
) -> TimeRecordSummaryOut:
    if project_id is not None and rest_token_scopes(request) is not None:
        raise PermissionDeniedError("个人项目需要 Web 会话")
    payload = await TimeRecordService().summarize(
        session, user.id, start=start, end=end, project_id=project_id
    )
    summary = TimeRecordSummaryOut.model_validate(payload)
    scopes = rest_token_scopes(request)
    visible = await _visible_event_links(
        request,
        session,
        user.id,
        (item.resource_id for item in summary.by_link if item.component_type == "VEVENT"),
    )
    summary.by_link = [
        item
        for item in summary.by_link
        if _link_visible(scopes, visible, item.component_type, item.resource_id)
    ]
    return summary


@router.post("", status_code=201, summary="新建工时记录", response_model=TimeRecordOut)
async def create_time_record(
    request: Request,
    body: TimeRecordCreateIn,
    session: ApiSession,
    user: TimeWriteUser,
) -> TimeRecordOut:
    await _require_link_access(request, session, user.id, body.linked_resource_id)
    if body.project_id is not None:
        if rest_token_scopes(request) is not None:
            raise PermissionDeniedError("个人项目需要 Web 会话")
        await require_project(session, user.id, body.project_id)
    row = await TimeRecordService().create(
        session,
        user.id,
        description=body.description,
        started_at=body.started_at,
        ended_at=body.ended_at,
        linked_resource_id=body.linked_resource_id,
        goal_polarity=body.goal_polarity,
        target_ended_at=body.target_ended_at,
        target_duration_ms=body.target_duration_ms,
    )
    if body.project_id is not None:
        row.project_id = body.project_id
        flag_modified(row, "updated_at")
        await session.flush()
    return (await _serialize_records(request, session, user.id, [row]))[0]


@router.get("/paused", summary="暂停中的计时")
async def paused_time_records(
    request: Request, session: ApiSession, user: TimeReadUser
) -> list[TimeRecordOut]:
    """暂停段仍参与各自窗口的工时统计。"""
    rows = await TimeRecordService().paused(session, user.id)
    return await _serialize_records(request, session, user.id, rows)


@router.post("/{record_id}/actions", summary="原子操作工时段")
async def transition_time_record(
    record_id: int, body: TimerActionIn, request: Request, session: ApiSession, user: TimeEditUser
) -> TimeRecordOut:
    """版本冲突返回 409；需要同时读写及来源访问权。"""
    if (body.target_id is None) != (body.target_version is None) or body.target_id == record_id:
        raise InvalidPayloadError("目标及版本不匹配")
    service = TimeRecordService()
    ids = [record_id]
    if body.target_id is not None:
        ids.append(body.target_id)
    await _require_link_access(request, session, user.id, body.linked_resource_id)
    rows = await service.lock_records(session, user.id, ids)
    for key in ids:
        await _require_existing_link_access(request, session, user.id, key)
    result = await service.transition(
        session,
        rows[record_id],
        body.action,
        body.version,
        at=body.at,
        goal_polarity=body.goal_polarity,
        target_duration_ms=body.target_duration_ms,
        target=rows.get(body.target_id) if body.target_id else None,
        target_version=body.target_version,
        description=body.description,
        linked_resource_id=body.linked_resource_id,
    )
    return (await _serialize_records(request, session, user.id, [result]))[0]


@router.get("/{record_id}", summary="工时记录详情", response_model=TimeRecordOut)
async def get_time_record(
    record_id: int, request: Request, session: ApiSession, user: TimeReadUser
) -> TimeRecordOut:
    row = await TimeRecordService().get(session, user.id, record_id)
    return (await _serialize_records(request, session, user.id, [row]))[0]


@router.patch("/{record_id}", summary="更新工时记录", response_model=TimeRecordOut)
async def patch_time_record(
    request: Request,
    record_id: int,
    body: TimeRecordPatchIn,
    session: ApiSession,
    user: TimeEditUser,
) -> TimeRecordOut:
    fields = body.model_dump(exclude_unset=True)
    if not fields:
        raise InvalidPayloadError("没有可更新的字段")
    await _require_link_access(request, session, user.id, body.linked_resource_id)
    if "project_id" in fields or "project_version" in fields:
        if rest_token_scopes(request) is not None:
            raise PermissionDeniedError("个人项目需要 Web 会话")
        if "project_id" not in fields:
            raise InvalidPayloadError("缺少项目字段")
        current = (await TimeRecordService().lock_records(session, user.id, [record_id]))[record_id]
        if (
            body.project_version != current.project_version
            or body.timer_version != current.timer_version
        ):
            raise ConflictError("工时或项目已变化，请刷新")
        await require_project(session, user.id, body.project_id)
        current.project_id = body.project_id
        current.project_version += 1
        flag_modified(current, "updated_at")
        await session.flush()
        if not fields.keys() - {"project_id", "project_version", "timer_version"}:
            return (await _serialize_records(request, session, user.id, [current]))[0]
    if "linked_resource_id" in fields:
        await _require_existing_link_access(request, session, user.id, record_id)
    row = await TimeRecordService().update(
        session,
        user.id,
        record_id,
        timer_version=body.timer_version,
        description=fields.get("description", UNSET),
        started_at=fields.get("started_at", UNSET),
        ended_at=fields.get("ended_at", UNSET),
        linked_resource_id=fields.get("linked_resource_id", UNSET),
        goal_polarity=fields.get("goal_polarity", UNSET),
        target_ended_at=fields.get("target_ended_at", UNSET),
        target_duration_ms=fields.get("target_duration_ms", UNSET),
        reminded_at=fields.get("reminded_at", UNSET),
        overrun_reminded_at=fields.get("overrun_reminded_at", UNSET),
    )
    return (await _serialize_records(request, session, user.id, [row]))[0]


@router.delete("/{record_id}", status_code=204, summary="删除工时记录")
async def delete_time_record(
    record_id: int,
    session: ApiSession,
    user: TimeDeleteUser,
    timer_version: int | None = Query(None, ge=1),
) -> None:
    await TimeRecordService().delete(session, user.id, record_id, timer_version=timer_version)
