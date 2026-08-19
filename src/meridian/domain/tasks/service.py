"""VTODO 读路径，经 EventService 过滤。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.db.models.calendar_index import CalendarIndex, CalendarOccurrence
from meridian.db.models.resource import DavResource
from meridian.db.types import ComponentType
from meridian.domain.events.service import EventService


@dataclass(frozen=True, slots=True)
class UndatedOccurrence:
    """无日期待办在列表里的占位行：没有可比较的 instance_start/end。"""

    resource_id: int
    collection_id: int
    recurrence_id: str | None = None
    instance_start: datetime | None = None
    instance_end: datetime | None = None


class TaskService:
    def __init__(self, events: EventService) -> None:
        self._events = events

    async def list_occurrences(
        self,
        session: AsyncSession,
        collection_ids: list[int],
        start: datetime,
        end: datetime,
        *,
        default_tzid: str,
        include_undated: bool = False,
    ) -> list[CalendarOccurrence | UndatedOccurrence]:
        """列出窗口内的待办实例。

        事务边界：调用方持有 session，只读。无日期待办没有 occurrence 行，
        ``include_undated=True`` 时从 ``calendar_index`` 补进占位行，不受
        ``start``/``end`` 窗口约束。
        """
        dated = await self._events.list_occurrences(
            session,
            collection_ids,
            start,
            end,
            component_type=ComponentType.VTODO,
            default_tzid=default_tzid,
        )
        if not include_undated:
            return list(dated)
        undated = await self._list_undated(session, collection_ids)
        dated_ids = {int(row.resource_id) for row in dated}
        extra = [row for row in undated if row.resource_id not in dated_ids]
        return [*dated, *extra]

    async def _list_undated(
        self, session: AsyncSession, collection_ids: list[int]
    ) -> list[UndatedOccurrence]:
        if not collection_ids:
            return []
        stmt = (
            select(CalendarIndex.resource_id, CalendarIndex.collection_id)
            .join(DavResource, DavResource.id == CalendarIndex.resource_id)
            .where(
                CalendarIndex.collection_id.in_(collection_ids),
                CalendarIndex.component_type == ComponentType.VTODO,
                CalendarIndex.dtstart_utc.is_(None),
                CalendarIndex.due_utc.is_(None),
                DavResource.deleted_at.is_(None),
            )
            .order_by(CalendarIndex.resource_id)
        )
        rows = (await session.execute(stmt)).all()
        return [
            UndatedOccurrence(
                resource_id=int(row.resource_id), collection_id=int(row.collection_id)
            )
            for row in rows
        ]
