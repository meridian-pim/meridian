"""日历投影重建与 occurrence 查询。"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import Clock, get_clock
from meridian.db.models.calendar_index import CalendarIndex, CalendarOccurrence
from meridian.db.models.resource import DavResource
from meridian.db.models.user import User
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.overlay.apply import view_etag
from meridian.domain.overlay.schemas import OverlayOccurrenceIn, OverlayOccurrenceOut
from meridian.domain.overlay.service import OverlayService
from meridian.formats.ical.parse import ParsedCalendarObject, parse
from meridian.formats.ical.recurrence import expand, format_recurrence_id, recurrence_until
from meridian.formats.ical.structure import CalComponent
from meridian.formats.ical.timemodel import classify_prop, vtimezone_map


class EventService:
    def __init__(self, runtime: RuntimeSettings, clock: Clock | None = None) -> None:
        self._runtime = runtime
        self._clock = clock or get_clock()

    def occurrence_window(self) -> tuple[datetime, datetime]:
        now = self._clock.now()
        start = now - timedelta(days=self._runtime.occurrence.past_window_days)
        end = now + timedelta(days=self._runtime.occurrence.future_window_days)
        return start, end

    async def rebuild_projection(
        self,
        session: AsyncSession,
        resource: DavResource,
        parsed: ParsedCalendarObject,
        *,
        default_tzid: str,
        clear: bool = True,
    ) -> None:
        if clear:
            await session.execute(
                delete(CalendarOccurrence).where(CalendarOccurrence.resource_id == resource.id)
            )
            await session.execute(
                delete(CalendarIndex).where(CalendarIndex.resource_id == resource.id)
            )
        span = parsed.span
        until = None
        if parsed.is_recurring:
            until = recurrence_until(parsed, default_tzid)
        undated = parsed.undated

        session.add(
            CalendarIndex(
                resource_id=resource.id,
                collection_id=resource.collection_id,
                component_type=parsed.component_type,
                summary=parsed.summary,
                description=parsed.description,
                location=parsed.location,
                time_type=span.start.time_type.value,
                tzid=None if undated else span.start.tzid,
                dtstart_utc=None if undated else span.start.utc,
                dtend_utc=None if undated else span.end.utc,
                dtstart_local=None if undated else span.start.local,
                dtend_local=None if undated else span.end.local,
                is_all_day=False if undated else span.start.is_all_day,
                due_utc=parsed.due.utc if parsed.due else None,
                completed_utc=parsed.completed_utc,
                percent_complete=parsed.percent_complete,
                status=parsed.status,
                priority=parsed.priority,
                classification=parsed.classification,
                sequence=parsed.sequence,
                is_recurring=parsed.is_recurring,
                recurrence_until=until,
                has_alarms=parsed.has_alarms,
            )
        )
        window_start, window_end = self.occurrence_window()
        occurrences = (
            []
            if undated
            else expand(
                parsed,
                window_start=window_start,
                window_end=window_end,
                default_tzid=default_tzid,
                max_instances=self._runtime.occurrence.max_per_resource,
            )
        )
        for item in occurrences:
            session.add(
                CalendarOccurrence(
                    resource_id=resource.id,
                    collection_id=resource.collection_id,
                    recurrence_id=item.recurrence_id,
                    instance_start=item.start.utc,
                    instance_end=item.end.utc,
                    instance_start_local=item.start.local,
                    is_exception=item.is_exception,
                    is_cancelled=item.is_cancelled,
                )
            )

    async def clear_projection(self, session: AsyncSession, resource_id: int) -> None:
        await session.execute(
            delete(CalendarOccurrence).where(CalendarOccurrence.resource_id == resource_id)
        )
        await session.execute(delete(CalendarIndex).where(CalendarIndex.resource_id == resource_id))
        await session.flush()

    async def list_occurrences(
        self,
        session: AsyncSession,
        collection_ids: list[int],
        start: datetime,
        end: datetime,
        *,
        component_type: str | None = None,
        default_tzid: str,
        include_cancelled: bool = False,
    ) -> list[CalendarOccurrence]:
        window_start, window_end = self.occurrence_window()
        in_window = start >= window_start and end <= window_end
        if in_window:
            overlap = CalendarOccurrence.instance_range.op("&&")(func.tstzrange(start, end, "[)"))
            zero_length = and_(
                CalendarOccurrence.instance_start == CalendarOccurrence.instance_end,
                CalendarOccurrence.instance_start >= start,
                CalendarOccurrence.instance_start < end,
            )
            stmt = select(CalendarOccurrence).where(
                CalendarOccurrence.collection_id.in_(collection_ids),
                or_(overlap, zero_length),
            )
            if not include_cancelled:
                stmt = stmt.where(CalendarOccurrence.is_cancelled.is_(False))
            if component_type:
                stmt = stmt.join(
                    CalendarIndex, CalendarIndex.resource_id == CalendarOccurrence.resource_id
                ).where(CalendarIndex.component_type == component_type)
            stmt = stmt.order_by(CalendarOccurrence.instance_start)
            return list((await session.scalars(stmt)).all())

        return await self._expand_outside_window(
            session,
            collection_ids,
            start,
            end,
            component_type,
            default_tzid,
            include_cancelled,
        )

    async def _expand_outside_window(
        self,
        session: AsyncSession,
        collection_ids: list[int],
        start: datetime,
        end: datetime,
        component_type: str | None,
        default_tzid: str,
        include_cancelled: bool,
    ) -> list[CalendarOccurrence]:
        stmt = select(CalendarIndex).where(CalendarIndex.collection_id.in_(collection_ids))
        if component_type:
            stmt = stmt.where(CalendarIndex.component_type == component_type)
        rows = list((await session.scalars(stmt)).all())
        results: list[CalendarOccurrence] = []
        for index in rows:
            resource = await session.get(DavResource, index.resource_id)
            if resource is None or resource.deleted_at is not None:
                continue
            parsed = parse(resource.raw_data, default_tzid=default_tzid)
            if parsed.component_type != index.component_type:
                continue
            for item in expand(
                parsed,
                window_start=start,
                window_end=end,
                default_tzid=default_tzid,
                max_instances=self._runtime.occurrence.max_per_resource,
            ):
                if item.is_cancelled and not include_cancelled:
                    continue
                results.append(
                    CalendarOccurrence(
                        resource_id=resource.id,
                        collection_id=resource.collection_id,
                        recurrence_id=item.recurrence_id,
                        instance_start=item.start.utc,
                        instance_end=item.end.utc,
                        instance_start_local=item.start.local,
                        is_exception=item.is_exception,
                        is_cancelled=item.is_cancelled,
                    )
                )
        results.sort(key=lambda row: row.instance_start)
        return results

    async def list_occurrence_views(
        self,
        session: AsyncSession,
        user_id: int,
        collection_ids: list[int],
        start: datetime,
        end: datetime,
        *,
        component_type: str | None = None,
        default_tzid: str,
        include_cancelled: bool = False,
        apply_overlay: bool = True,
    ) -> list[OverlayOccurrenceOut]:
        """列出窗口内实例并叠覆盖层。``list_occurrences`` 仍返回原文投影行。"""
        rows = await self.list_occurrences(
            session,
            collection_ids,
            start,
            end,
            component_type=component_type,
            default_tzid=default_tzid,
            include_cancelled=include_cancelled,
        )
        inputs = await self._overlay_inputs(session, rows, default_tzid=default_tzid)
        if apply_overlay:
            out = await OverlayService().apply_occurrences(
                session,
                user_id,
                inputs,
                start=start,
                end=end,
                collection_ids=collection_ids,
            )
        else:
            out = [_wrap_overlay_none(item) for item in inputs]
        if component_type:
            wanted = str(component_type)
            out = [item for item in out if str(item.component_type) == wanted]
        return out

    async def _overlay_inputs(
        self, session: AsyncSession, rows: list[CalendarOccurrence], *, default_tzid: str
    ) -> list[OverlayOccurrenceIn]:
        ids = list(dict.fromkeys(int(row.resource_id) for row in rows))
        packed = await _load_overlay_projections(session, ids)
        exception_ids = {
            int(row.resource_id)
            for row in rows
            if row.is_exception
            and packed.get(int(row.resource_id), {}).get("component_type") == "VEVENT"
        }
        exceptions = await _load_event_exceptions(session, exception_ids, default_tzid)
        out: list[OverlayOccurrenceIn] = []
        for row in rows:
            meta = packed.get(int(row.resource_id))
            if meta is None:
                continue
            exception = (
                exceptions.get((int(row.resource_id), row.recurrence_id))
                if row.recurrence_id is not None
                else None
            )
            out.append(
                OverlayOccurrenceIn(
                    collection_id=int(row.collection_id),
                    uid=_as_str(meta["uid"]) or "",
                    resource_id=int(row.resource_id),
                    recurrence_id=row.recurrence_id,
                    instance_start=row.instance_start,
                    instance_end=row.instance_end,
                    summary=exception.text("SUMMARY") if exception else _as_str(meta["summary"]),
                    description=exception.text("DESCRIPTION")
                    if exception
                    else _as_str(meta["description"]),
                    location=exception.text("LOCATION") if exception else _as_str(meta["location"]),
                    status=exception.text("STATUS") if exception else _as_str(meta["status"]),
                    percent_complete=_as_int(meta["percent_complete"]),
                    priority=(
                        _ical_int(exception.text("PRIORITY"))
                        if exception
                        else _as_int(meta["priority"])
                    ),
                    due_utc=_as_dt(meta["due_utc"]),
                    etag=_as_str(meta["etag"]),
                    component_type=_component_type(meta["component_type"]),
                    instance_start_local=row.instance_start_local,
                    is_all_day=meta["is_all_day"] is True,
                )
            )
        return out


async def _load_event_exceptions(
    session: AsyncSession, resource_ids: set[int], default_tzid: str
) -> dict[tuple[int, str], CalComponent]:
    """读取实例例外字段；缺失属性表示该实例没有对应值。"""
    if not resource_ids:
        return {}
    rows = await session.execute(
        select(DavResource.id, DavResource.raw_data, CalendarIndex.component_type)
        .join(CalendarIndex, CalendarIndex.resource_id == DavResource.id)
        .where(DavResource.id.in_(resource_ids), DavResource.deleted_at.is_(None))
    )
    result: dict[tuple[int, str], CalComponent] = {}
    for resource_id, raw, component_type in rows:
        if component_type != "VEVENT":
            continue
        parsed = parse(raw, default_tzid=default_tzid)
        tz_map = vtimezone_map(parsed.tree)
        for override in parsed.overrides:
            rid = override.get("RECURRENCE-ID")
            if rid is not None:
                point = classify_prop(rid, default_tzid=default_tzid, tz_map=tz_map)
                result[(resource_id, format_recurrence_id(point))] = override
    return result


async def _load_overlay_projections(
    session: AsyncSession, resource_ids: list[int]
) -> dict[int, dict[str, object]]:
    if not resource_ids:
        return {}
    stmt = (
        select(
            CalendarIndex.resource_id,
            CalendarIndex.summary,
            CalendarIndex.description,
            CalendarIndex.location,
            CalendarIndex.status,
            CalendarIndex.due_utc,
            CalendarIndex.priority,
            CalendarIndex.percent_complete,
            CalendarIndex.component_type,
            CalendarIndex.is_all_day,
            DavResource.uid,
            DavResource.etag,
        )
        .select_from(CalendarIndex)
        .join(DavResource, DavResource.id == CalendarIndex.resource_id)
        .where(
            CalendarIndex.resource_id.in_(resource_ids),
            DavResource.deleted_at.is_(None),
        )
    )
    packed: dict[int, dict[str, object]] = {}
    for row in (await session.execute(stmt)).all():
        uid = row.uid or ""
        packed[int(row.resource_id)] = {
            "uid": uid,
            "etag": row.etag,
            "summary": row.summary,
            "description": row.description,
            "location": row.location,
            "status": row.status,
            "due_utc": row.due_utc,
            "priority": row.priority,
            "percent_complete": row.percent_complete,
            "component_type": row.component_type,
            "is_all_day": row.is_all_day,
        }
    return packed


def _ical_int(value: str | None) -> int | None:
    return int(value) if value is not None and value in "0123456789" and len(value) == 1 else None


def _as_str(value: object) -> str | None:
    return str(value) if isinstance(value, str) else None


def _component_type(value: object) -> str:
    if value is None:
        return "VEVENT"
    return str(value)


def _as_int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _as_dt(value: object) -> datetime | None:
    return value if isinstance(value, datetime) else None


def _wrap_overlay_none(item: OverlayOccurrenceIn) -> OverlayOccurrenceOut:
    return OverlayOccurrenceOut(
        collection_id=item.collection_id,
        uid=item.uid,
        resource_id=item.resource_id,
        recurrence_id=item.recurrence_id,
        instance_start=item.instance_start,
        instance_end=item.instance_end,
        summary=item.summary,
        description=item.description,
        location=item.location,
        status=item.status,
        percent_complete=item.percent_complete,
        priority=item.priority,
        due_utc=item.due_utc,
        etag=item.etag,
        component_type=item.component_type,
        overlay="none",
        overlay_rev=0,
        view_etag=view_etag(item.etag, 0),
        patch={},
        instance_start_local=item.instance_start_local,
        is_all_day=item.is_all_day,
    )


async def user_tzid(session: AsyncSession, user_id: int, fallback: str) -> str:
    user = await session.get(User, user_id)
    if user is None:
        return fallback
    return user.default_tzid
