"""calendar_overlays 仓储。"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.db.models.calendar_overlay import CalendarOverlay
from meridian.db.types import OverlayKind, OverlayScope


class OverlayRepository:
    async def list_for_collections(
        self,
        session: AsyncSession,
        user_id: int,
        collection_ids: list[int],
    ) -> list[CalendarOverlay]:
        if not collection_ids:
            return []
        stmt = select(CalendarOverlay).where(
            CalendarOverlay.user_id == user_id,
            CalendarOverlay.collection_id.in_(collection_ids),
        )
        return list((await session.scalars(stmt)).all())

    async def list_for_uid(
        self,
        session: AsyncSession,
        user_id: int,
        collection_id: int,
        uid: str,
    ) -> list[CalendarOverlay]:
        stmt = select(CalendarOverlay).where(
            CalendarOverlay.user_id == user_id,
            CalendarOverlay.collection_id == collection_id,
            CalendarOverlay.uid == uid,
        )
        return list((await session.scalars(stmt)).all())

    async def list_for_user_uid(
        self,
        session: AsyncSession,
        user_id: int,
        uid: str,
    ) -> list[CalendarOverlay]:
        stmt = select(CalendarOverlay).where(
            CalendarOverlay.user_id == user_id,
            CalendarOverlay.uid == uid,
        )
        return list((await session.scalars(stmt)).all())

    async def get_window(
        self,
        session: AsyncSession,
        user_id: int,
        *,
        collection_id: int,
        uid: str,
        kind: OverlayKind,
        scope: OverlayScope,
        recurrence_id: str | None,
        range_start: datetime | None,
    ) -> CalendarOverlay | None:
        stmt = select(CalendarOverlay).where(
            CalendarOverlay.user_id == user_id,
            CalendarOverlay.collection_id == collection_id,
            CalendarOverlay.uid == uid,
            CalendarOverlay.kind == kind,
            CalendarOverlay.scope == scope,
        )
        if recurrence_id is None:
            stmt = stmt.where(CalendarOverlay.recurrence_id.is_(None))
        else:
            stmt = stmt.where(CalendarOverlay.recurrence_id == recurrence_id)
        if range_start is None:
            stmt = stmt.where(CalendarOverlay.range_start.is_(None))
        else:
            stmt = stmt.where(CalendarOverlay.range_start == range_start)
        return (await session.scalars(stmt.limit(1))).first()

    async def max_rev(self, session: AsyncSession, user_id: int, collection_id: int) -> int:
        stmt = select(func.coalesce(func.max(CalendarOverlay.overlay_rev), 0)).where(
            CalendarOverlay.user_id == user_id,
            CalendarOverlay.collection_id == collection_id,
        )
        return int(await session.scalar(stmt) or 0)

    async def next_rev(self, session: AsyncSession) -> int:
        value = await session.scalar(text("SELECT nextval('calendar_overlays_rev_seq')"))
        return int(value)

    async def add(self, session: AsyncSession, row: CalendarOverlay) -> CalendarOverlay:
        session.add(row)
        await session.flush()
        return row

    async def delete(self, session: AsyncSession, row: CalendarOverlay) -> None:
        await session.delete(row)
        await session.flush()

    async def delete_for_uid(
        self,
        session: AsyncSession,
        user_id: int,
        collection_id: int,
        uid: str,
    ) -> int:
        rows = await self.list_for_uid(session, user_id, collection_id, uid)
        for row in rows:
            await session.delete(row)
        await session.flush()
        return len(rows)
