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
from meridian.formats.ical.parse import ParsedCalendarObject, parse
from meridian.formats.ical.recurrence import expand, recurrence_until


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


async def user_tzid(session: AsyncSession, user_id: int, fallback: str) -> str:
    user = await session.get(User, user_id)
    if user is None:
        return fallback
    return user.default_tzid
