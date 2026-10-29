"""扫描工时和 occurrence projection，生成到期提醒 outbox。"""

from __future__ import annotations

import asyncio
import hashlib
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import Clock, get_clock
from meridian.core.errors import InvalidPayloadError
from meridian.core.logging import get_logger
from meridian.db.models.calendar_index import CalendarIndex, CalendarOccurrence
from meridian.db.models.collection import DavCollection
from meridian.db.models.resource import DavResource
from meridian.db.models.time_record import TimeRecord
from meridian.db.models.user import User
from meridian.domain.reminders.service import ReminderService
from meridian.domain.reminders.templates import ReminderTemplateError
from meridian.formats.ical.alarms import AlarmSpec, classify_alarms
from meridian.formats.ical.parse import ParsedCalendarObject
from meridian.formats.ical.parse import parse as parse_ical
from meridian.formats.ical.structure import CalComponent

log = get_logger(__name__)

_ALARM_LOOKBACK = timedelta(seconds=60)
_OCCURRENCE_HORIZON = timedelta(days=366)
_SCAN_BATCH_SIZE = 500
_PARSED_RESOURCE_CACHE_SIZE = 64


async def scan_reminders(session: AsyncSession, *, clock: Clock | None = None) -> int:
    """扫入到期的工时、VEVENT 与 VTODO 提醒；调用方负责提交。"""
    active_clock = clock or get_clock()
    now = active_clock.now()
    reminder_service = ReminderService()
    work_count = await _scan_time_records(session, reminder_service, now)
    alarm_count = await _scan_calendar_alarms(session, reminder_service, now)
    log.info(
        "meridian.reminders.scan_done",
        work_notifications=work_count,
        alarm_notifications=alarm_count,
    )
    return work_count + alarm_count


async def _scan_time_records(
    session: AsyncSession,
    service: ReminderService,
    now: datetime,
) -> int:
    """检查正在运行且有目标结束时间的工时记录。"""
    statement = (
        select(TimeRecord, User)
        .join(User, User.id == TimeRecord.user_id)
        .where(
            TimeRecord.ended_at.is_(None),
            User.deleted_at.is_(None),
            User.is_active.is_(True),
        )
        .order_by(TimeRecord.id)
    )
    queued = 0
    last_id = 0
    while True:
        rows = (
            await session.execute(
                statement.where(TimeRecord.id > last_id).limit(_SCAN_BATCH_SIZE)
            )
        ).all()
        if not rows:
            break
        last_id = rows[-1][0].id
        for record, user in rows:
            end_at = record.target_ended_at or record.planned_end_at
            if end_at is None:
                continue
            lead_minutes = max(0, int(user.time_reminder_lead_minutes))
            reminder_type: str
            marker: str
            if now >= end_at:
                if record.overrun_reminded_at is not None:
                    continue
                reminder_type = "work_overrun"
                marker = "overrun_reminded_at"
            elif (
                now >= end_at - timedelta(minutes=lead_minutes)
                and record.reminded_at is None
            ):
                reminder_type = "work_soon"
                marker = "reminded_at"
            else:
                continue
            if not await service.type_enabled(session, user.id, reminder_type):
                continue
            local_end = end_at.astimezone(ZoneInfo(user.default_tzid))
            variables: dict[str, object] = {
                "description": record.description,
                "end_at": local_end.strftime("%Y-%m-%d %H:%M"),
                "lead_minutes": lead_minutes,
                "overrun_minutes": max(0, int((now - end_at).total_seconds() // 60)),
            }
            event_key = f"{reminder_type}:time_record:{record.id}:{end_at.isoformat()}"
            try:
                notification_id = await service.trigger(
                    session,
                    user.id,
                    reminder_type,
                    variables,
                    event_key=event_key,
                    tag=_tag(event_key),
                )
            except (InvalidPayloadError, ReminderTemplateError):
                log.exception(
                    "meridian.reminders.work_enqueue_failed",
                    user_id=user.id,
                    time_record_id=record.id,
                    reminder_type=reminder_type,
                )
                continue
            if notification_id is None:
                continue
            result = await session.execute(
                update(TimeRecord)
                .where(
                    TimeRecord.id == record.id,
                    getattr(TimeRecord, marker).is_(None),
                )
                .values({marker: now})
                .returning(TimeRecord.id)
            )
            if result.scalar_one_or_none() is not None:
                queued += 1
    return queued


async def _scan_calendar_alarms(
    session: AsyncSession,
    service: ReminderService,
    now: datetime,
) -> int:
    """用 occurrence projection 对当前分钟内触发的 DISPLAY VALARM 去重入队。"""
    since = now - _ALARM_LOOKBACK
    horizon_start = now - _OCCURRENCE_HORIZON
    horizon_end = now + _OCCURRENCE_HORIZON
    statement = (
        select(CalendarOccurrence, CalendarIndex, DavResource, User)
        .join(CalendarIndex, CalendarIndex.resource_id == CalendarOccurrence.resource_id)
        .join(DavResource, DavResource.id == CalendarOccurrence.resource_id)
        .join(DavCollection, DavCollection.id == CalendarOccurrence.collection_id)
        .join(User, User.id == DavCollection.user_id)
        .where(
            CalendarOccurrence.instance_start >= horizon_start,
            CalendarOccurrence.instance_start <= horizon_end,
            CalendarOccurrence.is_cancelled.is_(False),
            CalendarIndex.component_type.in_(("VEVENT", "VTODO")),
            (CalendarIndex.has_alarms.is_(True) | CalendarIndex.is_recurring.is_(True)),
            DavResource.deleted_at.is_(None),
            DavCollection.deleted_at.is_(None),
            User.deleted_at.is_(None),
            User.is_active.is_(True),
            or_(
                CalendarIndex.status.is_(None),
                func.upper(CalendarIndex.status).not_in(("CANCELLED", "COMPLETED")),
            ),
            CalendarIndex.completed_utc.is_(None),
            CalendarIndex.percent_complete.is_(None) | (CalendarIndex.percent_complete < 100),
        )
        .order_by(CalendarOccurrence.instance_start, CalendarOccurrence.id)
    )
    parsed_cache: dict[int, ParsedCalendarObject | None] = {}
    queued = 0
    cursor_start: datetime | None = None
    cursor_id = 0
    while True:
        batch_statement = statement
        if cursor_start is not None:
            batch_statement = batch_statement.where(
                or_(
                    CalendarOccurrence.instance_start > cursor_start,
                    and_(
                        CalendarOccurrence.instance_start == cursor_start,
                        CalendarOccurrence.id > cursor_id,
                    ),
                )
            )
        rows = (await session.execute(batch_statement.limit(_SCAN_BATCH_SIZE))).all()
        if not rows:
            break
        cursor_start = rows[-1][0].instance_start
        cursor_id = rows[-1][0].id
        for occurrence, index, resource, user in rows:
            if resource.id in parsed_cache:
                parsed = parsed_cache.pop(resource.id)
                parsed_cache[resource.id] = parsed
            else:
                try:
                    parsed = await asyncio.to_thread(
                        parse_ical,
                        resource.raw_data,
                        default_tzid=user.default_tzid,
                    )
                    parsed_cache[resource.id] = parsed
                    if len(parsed_cache) > _PARSED_RESOURCE_CACHE_SIZE:
                        parsed_cache.pop(next(iter(parsed_cache)))
                except Exception:
                    parsed_cache[resource.id] = None
                    if len(parsed_cache) > _PARSED_RESOURCE_CACHE_SIZE:
                        parsed_cache.pop(next(iter(parsed_cache)))
                    log.exception(
                        "meridian.reminders.calendar_parse_failed",
                        resource_id=resource.id,
                        user_id=user.id,
                    )
                    continue
            if parsed is None:
                continue
            reminder_type = "event_alarm" if index.component_type == "VEVENT" else "task_alarm"
            if not await service.type_enabled(session, user.id, reminder_type):
                continue
            component, is_override = _component_for_occurrence(parsed, occurrence.recurrence_id)
            alarm_specs = _component_alarm_specs(component)
            if not alarm_specs:
                continue
            for alarm_index, (spec, alarm_description) in enumerate(alarm_specs):
                trigger_at = _alarm_trigger_at(
                    spec,
                    occurrence.instance_start,
                    occurrence.instance_end,
                )
                if trigger_at is None or trigger_at > now or trigger_at < since:
                    continue
                if spec.trigger_type == "absolute" and not is_override:
                    occurrence_identity = "master_absolute"
                else:
                    occurrence_identity = occurrence.recurrence_id or occurrence.instance_start.isoformat()
                alarm_key = (
                    f"{reminder_type}:resource:{resource.id}:{occurrence_identity}:"
                    f"{alarm_index}:{trigger_at.isoformat()}"
                )
                start_at = occurrence.instance_start
                end_at = occurrence.instance_end
                if spec.trigger_type == "absolute" and not is_override:
                    start_at = parsed.span.start.utc
                    end_at = parsed.span.end.utc
                variables: dict[str, object] = {
                    "summary": index.summary or "",
                    "description": index.description or "",
                    "location": index.location or "",
                    "start_at": start_at.astimezone(
                        ZoneInfo(user.default_tzid)
                    ).strftime("%Y-%m-%d %H:%M"),
                    "end_at": end_at.astimezone(
                        ZoneInfo(user.default_tzid)
                    ).strftime("%Y-%m-%d %H:%M"),
                    "trigger_at": trigger_at.astimezone(ZoneInfo(user.default_tzid)).strftime(
                        "%Y-%m-%d %H:%M"
                    ),
                    "alarm_description": alarm_description,
                    "recurrence_id": occurrence.recurrence_id or "",
                }
                try:
                    notification_id = await service.trigger(
                        session,
                        user.id,
                        reminder_type,
                        variables,
                        event_key=alarm_key,
                        tag=_tag(alarm_key),
                    )
                except (InvalidPayloadError, ReminderTemplateError):
                    log.exception(
                        "meridian.reminders.alarm_enqueue_failed",
                        user_id=user.id,
                        resource_id=resource.id,
                        recurrence_id=occurrence.recurrence_id,
                        alarm_index=alarm_index,
                    )
                    continue
                if notification_id is not None:
                    queued += 1
    return queued


def _component_for_occurrence(
    parsed: ParsedCalendarObject,
    recurrence_id: str | None,
) -> tuple[CalComponent, bool]:
    """选择实例覆盖组件；未覆盖闹钟时继承主组件闹钟。"""
    override = next(
        (
            item
            for item in parsed.overrides
            if recurrence_id is not None
            and item.get("RECURRENCE-ID") is not None
            and item.get("RECURRENCE-ID").value == recurrence_id
        ),
        None,
    )
    if override is not None and any(child.name == "VALARM" for child in override.components):
        return override, True
    return parsed.master, False


def _component_alarm_specs(component: CalComponent) -> list[tuple[AlarmSpec, str]]:
    """读取可安全解释的 DISPLAY 闹钟及其描述。"""
    alarms: list[tuple[AlarmSpec, str]] = []
    for child in component.components:
        if child.name != "VALARM":
            continue
        view = classify_alarms(CalComponent(name="ROOT", components=[child]))
        if view.alarms:
            alarms.append((view.alarms[0], child.text("DESCRIPTION") or ""))
    return alarms


def _alarm_trigger_at(
    spec: AlarmSpec,
    instance_start: datetime,
    instance_end: datetime,
) -> datetime | None:
    """根据 DTSTART / DTEND 计算实例闹钟的绝对触发时刻。"""
    if spec.trigger_type == "absolute":
        return spec.at
    if spec.offset_minutes is None:
        return None
    base = instance_end if spec.related == "END" else instance_start
    return base + timedelta(minutes=spec.offset_minutes)


def _tag(event_key: str) -> str:
    """生成长度固定的稳定浏览器通知 tag。"""
    digest = hashlib.sha256(event_key.encode("utf-8")).hexdigest()
    return f"meridian-reminder:{digest}"
