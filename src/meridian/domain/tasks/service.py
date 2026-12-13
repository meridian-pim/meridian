"""VTODO 读路径，经 EventService 过滤。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.db.models.calendar_index import CalendarIndex, CalendarOccurrence
from meridian.db.models.resource import DavResource
from meridian.db.types import ComponentType
from meridian.domain.events.service import EventService, _wrap_overlay_none
from meridian.domain.overlay.schemas import OverlayOccurrenceIn, OverlayOccurrenceOut
from meridian.domain.overlay.service import OverlayService

_UNDATED_OVERLAY_START = datetime(1970, 1, 1, tzinfo=UTC)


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
        include_resource_masters: bool = False,
        user_id: int | None = None,
        apply_overlay: bool = True,
    ) -> list[CalendarOccurrence | UndatedOccurrence | OverlayOccurrenceOut | SimpleNamespace]:
        """列出窗口内的待办实例。

        事务边界：调用方持有 session，只读。无日期待办没有 occurrence 行，
        ``include_undated=True`` 时从 ``calendar_index`` 补进占位行，不受
        ``start``/``end`` 窗口约束。传入 ``user_id`` 时走覆盖后视图。
        """
        if user_id is None:
            raw: list[
                CalendarOccurrence | UndatedOccurrence | OverlayOccurrenceOut | SimpleNamespace
            ] = []
            raw.extend(
                await self._list_raw(
                    session,
                    collection_ids,
                    start,
                    end,
                    default_tzid=default_tzid,
                    include_undated=include_undated,
                )
            )
            return raw
        dated = await self._events.list_occurrence_views(
            session,
            user_id,
            collection_ids,
            start,
            end,
            component_type=ComponentType.VTODO,
            default_tzid=default_tzid,
            apply_overlay=apply_overlay,
        )
        if not include_undated:
            undated: list[OverlayOccurrenceOut | SimpleNamespace] = []
        else:
            undated = await self._overlay_undated(
                session,
                user_id,
                collection_ids,
                start=start,
                end=end,
                apply_overlay=apply_overlay,
            )
        dated_ids = {int(row.resource_id) for row in dated if row.resource_id is not None}
        extra = [row for row in undated if _view_resource_id(row) not in dated_ids]
        if include_resource_masters:
            represented_ids = dated_ids | {
                resource_id for row in extra if (resource_id := _view_resource_id(row)) is not None
            }
            masters = await self._overlay_resource_masters(
                session,
                user_id,
                collection_ids,
                represented_ids=represented_ids,
                start=start,
                end=end,
                apply_overlay=apply_overlay,
            )
            extra.extend(masters)
        return [*dated, *extra]

    async def _list_raw(
        self,
        session: AsyncSession,
        collection_ids: list[int],
        start: datetime,
        end: datetime,
        *,
        default_tzid: str,
        include_undated: bool,
    ) -> list[CalendarOccurrence | UndatedOccurrence]:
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

    async def _overlay_undated(
        self,
        session: AsyncSession,
        user_id: int,
        collection_ids: list[int],
        *,
        start: datetime,
        end: datetime,
        apply_overlay: bool,
    ) -> list[OverlayOccurrenceOut | SimpleNamespace]:
        inputs = await self._undated_overlay_inputs(session, collection_ids)
        if not inputs:
            return []
        if apply_overlay:
            applied = await OverlayService().apply_occurrences(
                session,
                user_id,
                inputs,
                start=start,
                end=end,
                collection_ids=collection_ids,
            )
        else:
            applied = [_wrap_overlay_none(item) for item in inputs]
        out: list[OverlayOccurrenceOut | SimpleNamespace] = []
        for item in applied:
            if item.overlay == "add" and item.instance_start == _UNDATED_OVERLAY_START:
                continue
            if str(item.component_type) != str(ComponentType.VTODO):
                continue
            if item.instance_start == _UNDATED_OVERLAY_START:
                out.append(_as_undated_view(item))
            else:
                out.append(item)
        return out

    async def _overlay_resource_masters(
        self,
        session: AsyncSession,
        user_id: int,
        collection_ids: list[int],
        *,
        represented_ids: set[int],
        start: datetime,
        end: datetime,
        apply_overlay: bool,
    ) -> list[OverlayOccurrenceOut | SimpleNamespace]:
        """Add one master row per otherwise absent task resource, without expanding RRULEs."""
        if not collection_ids:
            return []
        stmt = (
            select(
                CalendarIndex.resource_id,
                CalendarIndex.collection_id,
                CalendarIndex.dtstart_utc,
                CalendarIndex.dtend_utc,
                CalendarIndex.is_all_day,
                CalendarIndex.due_utc,
                CalendarIndex.summary,
                CalendarIndex.description,
                CalendarIndex.location,
                CalendarIndex.status,
                CalendarIndex.percent_complete,
                CalendarIndex.priority,
                DavResource.uid,
                DavResource.etag,
            )
            .join(DavResource, DavResource.id == CalendarIndex.resource_id)
            .where(
                CalendarIndex.collection_id.in_(collection_ids),
                CalendarIndex.component_type == ComponentType.VTODO,
                DavResource.deleted_at.is_(None),
            )
            .order_by(CalendarIndex.resource_id)
        )
        if represented_ids:
            stmt = stmt.where(CalendarIndex.resource_id.not_in(represented_ids))
        inputs: list[OverlayOccurrenceIn] = []
        for row in (await session.execute(stmt)).all():
            anchor = row.dtstart_utc or row.due_utc
            if anchor is None:
                # Truly undated tasks already come from _overlay_undated.
                continue
            inputs.append(
                OverlayOccurrenceIn(
                    collection_id=int(row.collection_id),
                    uid=row.uid or "",
                    resource_id=int(row.resource_id),
                    recurrence_id=None,
                    instance_start=anchor,
                    instance_end=row.dtend_utc or anchor,
                    summary=row.summary,
                    description=row.description,
                    location=row.location,
                    status=row.status,
                    percent_complete=row.percent_complete,
                    priority=row.priority,
                    due_utc=row.due_utc,
                    etag=row.etag,
                    component_type=ComponentType.VTODO,
                    is_all_day=bool(row.is_all_day),
                )
            )
        if not inputs:
            return []
        if apply_overlay:
            return list(
                await OverlayService().apply_occurrences(
                    session,
                    user_id,
                    inputs,
                    start=start,
                    end=end,
                    collection_ids=collection_ids,
                )
            )
        return [_wrap_overlay_none(item) for item in inputs]

    async def _undated_overlay_inputs(
        self, session: AsyncSession, collection_ids: list[int]
    ) -> list[OverlayOccurrenceIn]:
        if not collection_ids:
            return []
        stmt = (
            select(
                CalendarIndex.resource_id,
                CalendarIndex.collection_id,
                CalendarIndex.summary,
                CalendarIndex.description,
                CalendarIndex.location,
                CalendarIndex.status,
                CalendarIndex.percent_complete,
                CalendarIndex.priority,
                CalendarIndex.due_utc,
                CalendarIndex.is_all_day,
                DavResource.uid,
                DavResource.etag,
            )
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
            OverlayOccurrenceIn(
                collection_id=int(row.collection_id),
                uid=row.uid or "",
                resource_id=int(row.resource_id),
                recurrence_id=None,
                instance_start=_UNDATED_OVERLAY_START,
                instance_end=_UNDATED_OVERLAY_START,
                summary=row.summary,
                description=row.description,
                location=row.location,
                status=row.status,
                percent_complete=row.percent_complete,
                priority=row.priority,
                due_utc=row.due_utc,
                etag=row.etag,
                component_type=ComponentType.VTODO,
                is_all_day=bool(row.is_all_day),
            )
            for row in rows
        ]


def _view_resource_id(row: OverlayOccurrenceOut | SimpleNamespace) -> int | None:
    rid = getattr(row, "resource_id", None)
    return None if rid is None else int(rid)


def _as_undated_view(item: OverlayOccurrenceOut) -> SimpleNamespace:
    return SimpleNamespace(
        collection_id=item.collection_id,
        uid=item.uid,
        resource_id=item.resource_id,
        recurrence_id=item.recurrence_id,
        instance_start=None,
        instance_end=None,
        summary=item.summary,
        description=item.description,
        location=item.location,
        status=item.status,
        percent_complete=item.percent_complete,
        priority=item.priority,
        due_utc=item.due_utc,
        etag=item.etag,
        component_type=item.component_type,
        is_all_day=item.is_all_day,
        overlay=item.overlay,
        overlay_rev=item.overlay_rev,
        view_etag=item.view_etag,
        patch=item.patch,
        overlay_hidden=item.overlay == "hide",
    )
