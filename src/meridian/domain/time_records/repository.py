"""time_records 仓储。"""

from __future__ import annotations

from datetime import datetime
from typing import cast

from sqlalchemy import Select, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.db.models.calendar_index import CalendarIndex
from meridian.db.models.collection import DavCollection
from meridian.db.models.resource import DavResource
from meridian.db.models.time_record import TimeRecord

_LINKABLE = ("VEVENT", "VTODO")


class TimeRecordRepository:
    async def get(self, session: AsyncSession, record_id: int) -> TimeRecord | None:
        return await session.get(TimeRecord, record_id)

    async def lock(self, session: AsyncSession, user_id: int, ids: list[int]) -> list[TimeRecord]:
        """按固定顺序锁住本人的工时；等待后刷新可能已读取的权限快照。"""
        stmt = (
            select(TimeRecord)
            .where(TimeRecord.user_id == user_id, TimeRecord.id.in_(ids))
            .order_by(TimeRecord.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return list((await session.scalars(stmt)).all())

    async def list_paused(self, session: AsyncSession, user_id: int) -> list[TimeRecord]:
        """列出当前账号可续计的已截断段。"""
        stmt = (
            select(TimeRecord)
            .where(TimeRecord.user_id == user_id, TimeRecord.paused.is_(True))
            .order_by(TimeRecord.ended_at.desc(), TimeRecord.id.desc())
        )
        return list((await session.scalars(stmt)).all())

    async def add(self, session: AsyncSession, row: TimeRecord) -> TimeRecord:
        session.add(row)
        await session.flush()
        return row

    async def delete(self, session: AsyncSession, row: TimeRecord) -> None:
        await session.delete(row)
        await session.flush()

    async def list_running(self, session: AsyncSession, user_id: int) -> list[TimeRecord]:
        stmt = (
            select(TimeRecord)
            .where(TimeRecord.user_id == user_id, TimeRecord.ended_at.is_(None))
            .order_by(TimeRecord.started_at.desc(), TimeRecord.id.desc())
        )
        return list((await session.scalars(stmt)).all())

    async def list_window(
        self,
        session: AsyncSession,
        user_id: int,
        *,
        start: datetime | None,
        end: datetime | None,
        linked_resource_id: int | None,
        before_started_at: datetime | None,
        before_id: int | None,
        limit: int,
        running_until: datetime | None = None,
        project_id: int | None = None,
    ) -> list[TimeRecord]:
        stmt = select(TimeRecord).where(TimeRecord.user_id == user_id)
        if project_id is not None:
            stmt = stmt.where(TimeRecord.project_id == project_id)
        stmt = _apply_filters(stmt, start=start, end=end, linked_resource_id=linked_resource_id)
        if running_until is not None and start is not None:
            # 日历只显示已经发生的工时。先过滤再取页，避免进行中记录占用未来窗口的游标。
            finished = TimeRecord.ended_at.is_not(None)
            if start >= running_until:
                stmt = stmt.where(finished)
            else:
                stmt = stmt.where(or_(finished, TimeRecord.started_at < running_until))
        if before_started_at is not None and before_id is not None:
            stmt = stmt.where(
                or_(
                    TimeRecord.started_at < before_started_at,
                    (TimeRecord.started_at == before_started_at) & (TimeRecord.id < before_id),
                )
            )
        stmt = stmt.order_by(TimeRecord.started_at.desc(), TimeRecord.id.desc()).limit(limit)
        return list((await session.scalars(stmt)).all())

    async def list_for_summary(
        self,
        session: AsyncSession,
        user_id: int,
        *,
        start: datetime,
        end: datetime,
        project_id: int | None = None,
    ) -> list[TimeRecord]:
        stmt = select(TimeRecord).where(TimeRecord.user_id == user_id)
        if project_id is not None:
            stmt = stmt.where(TimeRecord.project_id == project_id)
        stmt = _apply_filters(stmt, start=start, end=end, linked_resource_id=None)
        stmt = stmt.order_by(TimeRecord.started_at.asc(), TimeRecord.id.asc())
        return list((await session.scalars(stmt)).all())

    async def get_linkable(
        self,
        session: AsyncSession,
        user_id: int,
        resource_id: int,
    ) -> tuple[DavResource, CalendarIndex | None] | None:
        stmt = (
            select(DavResource, CalendarIndex)
            .join(DavCollection, DavCollection.id == DavResource.collection_id)
            .outerjoin(CalendarIndex, CalendarIndex.resource_id == DavResource.id)
            .where(
                DavResource.id == resource_id,
                DavCollection.user_id == user_id,
                DavResource.deleted_at.is_(None),
                DavResource.component_type.in_(_LINKABLE),
            )
        )
        row = (await session.execute(stmt)).first()
        if row is None:
            return None
        resource, index = row
        return cast(DavResource, resource), cast(CalendarIndex | None, index)


def _apply_filters(
    stmt: Select[tuple[TimeRecord]],
    *,
    start: datetime | None,
    end: datetime | None,
    linked_resource_id: int | None,
) -> Select[tuple[TimeRecord]]:
    if linked_resource_id is not None:
        stmt = stmt.where(TimeRecord.linked_resource_id == linked_resource_id)
    if start is not None and end is not None:
        stmt = stmt.where(
            TimeRecord.started_at < end,
            or_(TimeRecord.ended_at.is_(None), TimeRecord.ended_at > start),
        )
    return stmt
