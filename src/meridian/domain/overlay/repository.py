"""calendar_overlays 仓储。"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Integer, Text, and_, column, func, select, table, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from meridian.db.models.calendar_overlay import CalendarOverlay
from meridian.db.types import OverlayKind, OverlayScope

_UID_REVISIONS = table(
    "calendar_overlay_uid_rev",
    column("user_id", Integer),
    column("collection_id", Integer),
    column("uid", Text),
    column("revision", Integer),
)

_COLLECTION_REVISIONS = table(
    "calendar_overlay_collection_rev",
    column("user_id", Integer),
    column("collection_id", Integer),
    column("revision", Integer),
)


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
        return list((await session.scalars(stmt.execution_options(populate_existing=True))).all())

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
        return list((await session.scalars(stmt.execution_options(populate_existing=True))).all())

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
        return list((await session.scalars(stmt.execution_options(populate_existing=True))).all())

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

    async def view_rows(
        self,
        session: AsyncSession,
        user_id: int,
        collection_ids: list[int],
        *,
        uid: str | None = None,
    ) -> list[tuple[int, str, CalendarOverlay | None, int]]:
        """在同一条语句读取覆盖行和恢复修订号，包括已无覆盖行的 UID。"""
        if not collection_ids:
            return []
        revisions = _UID_REVISIONS
        patches = select(CalendarOverlay).where(
            CalendarOverlay.user_id == user_id,
            CalendarOverlay.collection_id.in_(collection_ids),
        )
        marks = select(revisions).where(
            revisions.c.user_id == user_id, revisions.c.collection_id.in_(collection_ids)
        )
        if uid is not None:
            patches = patches.where(CalendarOverlay.uid == uid)
            marks = marks.where(revisions.c.uid == uid)
        overlay = aliased(CalendarOverlay, patches.subquery())
        mark = marks.subquery()
        stmt = (
            select(
                func.coalesce(overlay.collection_id, mark.c.collection_id),
                func.coalesce(overlay.uid, mark.c.uid),
                overlay,
                func.coalesce(mark.c.revision, 0),
            )
            .select_from(overlay)
            .join(
                mark,
                and_(overlay.collection_id == mark.c.collection_id, overlay.uid == mark.c.uid),
                full=True,
            )
            .execution_options(populate_existing=True)
        )
        return [(cid, row_uid, row, rev) for cid, row_uid, row, rev in await session.execute(stmt)]

    async def max_rev(self, session: AsyncSession, user_id: int, collection_id: int) -> int:
        rows = select(func.max(CalendarOverlay.overlay_rev)).where(
            CalendarOverlay.user_id == user_id, CalendarOverlay.collection_id == collection_id
        )
        marks = _COLLECTION_REVISIONS
        deletion = select(marks.c.revision).where(
            marks.c.user_id == user_id, marks.c.collection_id == collection_id
        )
        stmt = select(func.greatest(0, rows.scalar_subquery(), deletion.scalar_subquery()))
        return int(await session.scalar(stmt) or 0)

    async def record_collection_rev(
        self, session: AsyncSession, user_id: int, collection_id: int, revision: int
    ) -> None:
        await session.execute(
            text(
                "INSERT INTO calendar_overlay_collection_rev (user_id, collection_id, revision) "
                "VALUES (:user_id, :collection_id, :revision) "
                "ON CONFLICT (user_id, collection_id) DO UPDATE SET revision = "
                "GREATEST(calendar_overlay_collection_rev.revision, EXCLUDED.revision)"
            ),
            {"user_id": user_id, "collection_id": collection_id, "revision": revision},
        )

    async def record_uid_rev(
        self, session: AsyncSession, user_id: int, collection_id: int, uid: str, revision: int
    ) -> None:
        await session.execute(
            text(
                "INSERT INTO calendar_overlay_uid_rev (user_id, collection_id, uid, revision) "
                "VALUES (:user_id, :collection_id, :uid, :revision) "
                "ON CONFLICT (user_id, collection_id, uid) DO UPDATE SET revision = EXCLUDED.revision"
            ),
            {"user_id": user_id, "collection_id": collection_id, "uid": uid, "revision": revision},
        )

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
        *,
        add_only: bool = False,
    ) -> int:
        rows = await self.list_for_uid(session, user_id, collection_id, uid)
        if add_only:
            # 同 UID 原文出现后，其覆盖行仍归来源资源所有。
            rows = [row for row in rows if row.resource_id is None]
        for row in rows:
            await session.delete(row)
        await session.flush()
        return len(rows)
