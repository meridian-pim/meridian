"""Widget 聚合：今日日程 / 待办 / 重要日期，以及 kiosk cookie 引导。"""

from __future__ import annotations

from datetime import datetime, timedelta
from functools import cmp_to_key
from typing import Any

from fastapi import APIRouter, Query, Request, Response

from meridian.api.deps import (
    ApiSession,
    ApiWidgetUser,
    check_widget_rate_limit,
    client_ip,
)
from meridian.api.schemas.events import EventOccurrenceOut
from meridian.api.schemas.tasks import TaskOccurrenceOut
from meridian.api.schemas.widget import WidgetDateOccurrence, WidgetSessionIn, WidgetTodayOut
from meridian.api.session import dump_widget_cookie, set_widget_cookie
from meridian.api.v1._serializers import (
    list_occurrence_page,
    load_generated_kinds,
    project_task_deadlines,
    resolve_calendar_ids,
)
from meridian.core.clock import get_clock
from meridian.core.errors import AuthenticationError, InvalidPayloadError, NotFoundError
from meridian.db.types import SourceType
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.app_settings.service import AppSettingsService
from meridian.domain.collections.service import CollectionService
from meridian.domain.events.service import EventService
from meridian.domain.task_sort_presets.compare import compare_tasks
from meridian.domain.task_sort_presets.schemas import TaskSortKey, validate_keys
from meridian.domain.task_sort_presets.service import TaskSortPresetService
from meridian.domain.tasks.service import TaskService
from meridian.domain.widget_tokens.service import WidgetTokenService

router = APIRouter(prefix="/widget", tags=["widget"])

_WIDGET_CAP = 100
_TASK_LOOKBACK_DAYS = 365
_SECTIONS = frozenset({"events", "tasks", "dates"})


def _today_window(tzid: str) -> tuple[datetime, datetime]:
    start = get_clock().now_in(tzid).replace(hour=0, minute=0, second=0, microsecond=0)
    return start, start + timedelta(days=1)


def _event_service(request: Request) -> EventService:
    runtime: RuntimeSettings = request.state.runtime
    return EventService(runtime, get_clock())


def _clamp_days(days: int) -> int:
    return min(max(days, 1), 31)


def _requested_sections(raw: str | None) -> frozenset[str]:
    if raw is not None and raw.strip().casefold() == "none":
        return frozenset()
    if raw is None or not raw.strip():
        return _SECTIONS
    parts = {part.strip().casefold() for part in raw.split(",") if part.strip()}
    selected = parts & _SECTIONS
    return frozenset(selected) or _SECTIONS


def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed


def _next_and_current(
    events: list[EventOccurrenceOut], now: datetime
) -> tuple[int | str | None, list[int | str]]:
    next_id: int | str | None = None
    next_start: datetime | None = None
    current: list[int | str] = []
    seen_current: set[int | str] = set()
    for item in events:
        if item.is_all_day:
            continue
        start = _parse_iso(item.instance_start)
        end = _parse_iso(item.instance_end)
        if start is None:
            continue
        if start >= now and (next_start is None or start < next_start):
            next_id = item.id
            next_start = start
        if end is not None and start <= now < end and item.id not in seen_current:
            current.append(item.id)
            seen_current.add(item.id)
    return next_id, current


def _ident_sort_key(value: int | str) -> tuple[int, str]:
    if isinstance(value, int):
        return (0, f"{value:020d}")
    return (1, str(value))


def _deadline(due: datetime, *, all_day: bool, today_start: datetime) -> datetime:
    """纯日期按账号的次日零点截止，换时日也沿用民用日边界。"""
    if not all_day:
        return due
    local = due.astimezone(today_start.tzinfo)
    return local.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)


def _past_deadline(marker: datetime | None, now: datetime, all_day: bool) -> bool:
    return marker is not None and (marker < now or (marker == now and all_day))


def _task_marker(item: TaskOccurrenceOut, today_start: datetime) -> datetime | None:
    due = _parse_iso(item.due)
    if due is not None:
        return _deadline(due, all_day=item.is_all_day, today_start=today_start)
    return _parse_iso(item.instance_end) or _parse_iso(item.instance_start)


def _task_overlaps_today(
    item: TaskOccurrenceOut, today_start: datetime, today_end: datetime
) -> bool:
    due = _parse_iso(item.due)
    if due is not None and today_start <= due < today_end:
        return True
    start = _parse_iso(item.instance_start)
    end = _parse_iso(item.instance_end)
    if start is None and end is None:
        return False
    inst_start = start or today_start
    inst_end = end or inst_start
    return inst_start < today_end and inst_end > today_start


def _row_dt(value: object) -> datetime | None:
    return value if isinstance(value, datetime) else None


def _row_marker(row: Any, today_start: datetime) -> datetime | None:
    due = _row_dt(getattr(row, "due_utc", None))
    if due is not None:
        return _deadline(due, all_day=row.is_all_day, today_start=today_start)
    return _row_dt(row.instance_end) or _row_dt(row.instance_start)


def _row_overlaps_today(row: Any, today_start: datetime, today_end: datetime) -> bool:
    due = _row_dt(getattr(row, "due_utc", None))
    if due is not None and today_start <= due < today_end:
        return True
    start = row.instance_start
    end = row.instance_end
    if start is None and end is None:
        return False
    inst_start = start or today_start
    inst_end = end or inst_start
    return inst_start < today_end and inst_end > today_start


def _select_task_rows(
    rows: list[Any],
    *,
    now: datetime,
    today_start: datetime,
    today_end: datetime,
    cap: int,
) -> list[Any]:
    """先筛逾期待办 + 今日重叠，再按逾期优先排序，避免分页截掉最近条目。"""
    kept: list[Any] = []
    for row in rows:
        marker = _row_marker(row, today_start)
        overdue = _past_deadline(marker, now, row.is_all_day)
        if overdue or _row_overlaps_today(row, today_start, today_end):
            kept.append(row)

    def sort_key(row: Any) -> tuple[bool, datetime, int]:
        marker = _row_marker(row, today_start)
        overdue = _past_deadline(marker, now, row.is_all_day)
        start = row.instance_start or marker or now
        rid = getattr(row, "resource_id", None)
        return (not overdue, start, 0 if rid is None else int(rid))

    kept.sort(key=sort_key)
    return kept[:cap]


def _widget_tasks(
    items: list[TaskOccurrenceOut],
    *,
    now: datetime,
    today_start: datetime,
    today_end: datetime,
    keys: list[TaskSortKey] | None = None,
) -> list[TaskOccurrenceOut]:
    kept: list[TaskOccurrenceOut] = []
    for item in items:
        marker = _task_marker(item, today_start)
        overdue = _past_deadline(marker, now, item.is_all_day)
        if overdue or _task_overlaps_today(item, today_start, today_end):
            kept.append(item)

    if keys:
        kept.sort(key=cmp_to_key(lambda a, b: compare_tasks(a, b, keys)))
    else:

        def sort_key(item: TaskOccurrenceOut) -> tuple[bool, datetime, tuple[int, str]]:
            marker = _task_marker(item, today_start)
            overdue = _past_deadline(marker, now, item.is_all_day)
            start = _parse_iso(item.instance_start) or marker or now
            return (not overdue, start, _ident_sort_key(item.id))

        kept.sort(key=sort_key)
    return kept[:_WIDGET_CAP]


async def _default_task_sort_keys(session: Any, user_id: int) -> list[TaskSortKey] | None:
    row = await TaskSortPresetService().get_default_for_user(session, user_id)
    if row is None:
        return None
    try:
        parsed = validate_keys(row.keys)
    except InvalidPayloadError:
        return None
    return parsed or None


async def _widget_events(
    request: Request,
    session: Any,
    user: Any,
    today_start: datetime,
    today_end: datetime,
    *,
    event_days: int = 1,
    selected_calendar_ids: list[int] | None = None,
) -> list[EventOccurrenceOut]:
    collection_ids = (
        await resolve_calendar_ids(session, user, None, component="VEVENT")
        if selected_calendar_ids is None
        else selected_calendar_ids
    )
    if collection_ids:
        rows = await CollectionService().list_calendars(session, user.id)
        calendars_by_id = {row.id: row for row in rows}
        unknown_ids = set(collection_ids) - calendars_by_id.keys()
        if unknown_ids:
            raise NotFoundError("一个或多个日历不存在")
        # 默认聚合继续排除派生日历；显式选择时尊重用户指定的日历列表。
        if selected_calendar_ids is None:
            generated = {row.id for row in rows if row.source_type == SourceType.GENERATED}
            collection_ids = [item for item in collection_ids if item not in generated]
    if not collection_ids:
        return []
    occurrences = await _event_service(request).list_occurrence_views(
        session,
        int(user.id),
        collection_ids,
        today_start,
        today_start + timedelta(days=_clamp_days(event_days)),
        component_type="VEVENT",
        default_tzid=user.default_tzid,
        apply_overlay=True,
    )
    page = await list_occurrence_page(
        session,
        user,
        occurrences,
        tags_any=None,
        tags_all=None,
        tags_not=None,
        q=None,
        status=None,
        limit=_WIDGET_CAP,
        cursor=None,
        item_model=EventOccurrenceOut,
        all_day_as_date=False,
    )
    return list(page.items)


async def _list_widget_tasks(
    request: Request,
    session: Any,
    user: Any,
    today_start: datetime,
    today_end: datetime,
    now: datetime,
) -> list[TaskOccurrenceOut]:
    collection_ids = await resolve_calendar_ids(session, user, None, component="VTODO")
    if not collection_ids:
        return []
    window_start = now - timedelta(days=_TASK_LOOKBACK_DAYS)
    occurrences = await TaskService(_event_service(request)).list_occurrences(
        session,
        collection_ids,
        window_start,
        today_end,
        default_tzid=user.default_tzid,
        user_id=int(user.id),
        apply_overlay=True,
    )
    projected = await project_task_deadlines(
        session, list(occurrences), user_id=user.id, tzid=user.default_tzid
    )
    candidates = _select_task_rows(
        projected,
        now=now,
        today_start=today_start,
        today_end=today_end,
        cap=200,
    )
    page = await list_occurrence_page(
        session,
        user,
        candidates,
        tags_any=None,
        tags_all=None,
        tags_not=None,
        q=None,
        status=None,
        limit=200,
        cursor=None,
        exclude_statuses=frozenset({"COMPLETED"}),
        item_model=TaskOccurrenceOut,
        all_day_as_date=False,
    )
    keys = await _default_task_sort_keys(session, user.id)
    return _widget_tasks(
        list(page.items),
        now=now,
        today_start=today_start,
        today_end=today_end,
        keys=keys,
    )


async def _widget_dates(
    request: Request,
    session: Any,
    user: Any,
    today_start: datetime,
    days: int,
) -> list[WidgetDateOccurrence]:
    runtime: RuntimeSettings = request.state.runtime
    try:
        highlights = await CollectionService().get_by_slug(
            session,
            user.id,
            "calendar",
            runtime.collections.default_highlights_slug,
        )
    except NotFoundError:
        return []
    window_end = today_start + timedelta(days=days)
    occurrences = await _event_service(request).list_occurrences(
        session,
        [highlights.id],
        today_start,
        window_end,
        component_type="VEVENT",
        default_tzid=user.default_tzid,
    )
    page = await list_occurrence_page(
        session,
        user,
        occurrences,
        tags_any=None,
        tags_all=None,
        tags_not=None,
        q=None,
        status=None,
        limit=_WIDGET_CAP,
        cursor=None,
        item_model=EventOccurrenceOut,
        all_day_as_date=False,
    )
    kinds = await load_generated_kinds(
        session, [item_id for item in page.items if isinstance(item_id := item.id, int)]
    )
    return [
        WidgetDateOccurrence.model_validate(
            {
                **item.model_dump(),
                "generated_kind": kinds.get(item.id) if isinstance(item.id, int) else None,
            }
        )
        for item in page.items
    ]


@router.post("/session", summary="用 widget token 签发 meridian_widget cookie", status_code=204)
async def create_widget_session(
    body: WidgetSessionIn,
    request: Request,
    response: Response,
    session: ApiSession,
) -> Response:
    runtime = await AppSettingsService().get_snapshot(session)
    request.state.runtime = runtime
    ip = client_ip(request)
    check_widget_rate_limit(runtime, ip=ip)
    verified = await WidgetTokenService().verify(session, body.token, client_ip=ip)
    if verified is None:
        raise AuthenticationError("widget token 无效或已吊销")
    check_widget_rate_limit(runtime, ip=ip, token_id=verified.token_id, ip_already_checked=True)
    secret = request.app.state.settings.app_secret
    max_age = runtime.widget.session_max_age
    if verified.expires_at is not None:
        remaining_seconds = int((verified.expires_at - get_clock().now()).total_seconds())
        max_age = min(max_age, max(0, remaining_seconds))
    set_widget_cookie(
        response,
        request,
        dump_widget_cookie(
            secret,
            user_id=verified.user_id,
            token_id=verified.token_id,
            key_version=verified.key_version,
        ),
        max_age=max_age,
        require_https=runtime.security.require_https,
    )
    response.status_code = 204
    return response


@router.get("/today", summary="今日日程、待办与即将到来的重要日期", response_model=WidgetTodayOut)
async def widget_today(
    request: Request,
    session: ApiSession,
    user: ApiWidgetUser,
    days: int = Query(default=7),
    sections: str | None = Query(default=None),
    event_days: int = Query(default=1, ge=1, le=31),
    calendar_ids: str | None = Query(default=None),
) -> WidgetTodayOut:
    tzid = str(user.default_tzid)
    clock = get_clock()
    now = clock.now()
    today_start, today_end = _today_window(tzid)
    wanted = _requested_sections(sections)
    horizon = _clamp_days(days)
    selected_calendar_ids: list[int] | None = None
    if calendar_ids is not None:
        selected_calendar_ids = []
        if calendar_ids.strip():
            try:
                selected_calendar_ids = [int(item.strip()) for item in calendar_ids.split(",")]
            except ValueError as exc:
                raise InvalidPayloadError("calendar_ids 必须是逗号分隔的正整数") from exc
            if any(item <= 0 for item in selected_calendar_ids):
                raise InvalidPayloadError("calendar_ids 必须是正整数")
            if len(set(selected_calendar_ids)) != len(selected_calendar_ids):
                raise InvalidPayloadError("calendar_ids 不得重复")
    writable = bool(getattr(request.state, "widget_writable", False))

    events: list[EventOccurrenceOut] = []
    tasks: list[TaskOccurrenceOut] = []
    dates: list[WidgetDateOccurrence] = []
    if "events" in wanted:
        events = await _widget_events(
            request,
            session,
            user,
            today_start,
            today_end,
            event_days=event_days,
            selected_calendar_ids=selected_calendar_ids,
        )
    if "tasks" in wanted:
        tasks = await _list_widget_tasks(request, session, user, today_start, today_end, now)
    if "dates" in wanted:
        dates = await _widget_dates(request, session, user, today_start, horizon)

    next_event_id, current_event_ids = _next_and_current(events, now)
    return WidgetTodayOut(
        date=clock.today_in(tzid).isoformat(),
        now=now.isoformat(),
        tzid=tzid,
        locale_preference=user.locale_preference,
        writable=writable,
        next_event_id=next_event_id,
        current_event_ids=current_event_ids,
        events=events,
        tasks=tasks,
        dates=dates,
    )
