"""VTODO 读路径，经 EventService 过滤。"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from meridian.db.models.calendar_index import CalendarOccurrence
from meridian.db.types import ComponentType
from meridian.domain.events.service import EventService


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
        default_tzid: str = "UTC",
    ) -> list[CalendarOccurrence]:
        return await self._events.list_occurrences(
            session,
            collection_ids,
            start,
            end,
            component_type=ComponentType.VTODO,
            default_tzid=default_tzid,
        )
