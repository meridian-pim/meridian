"""只读日历覆盖层。独立表，不走 ResourceService.put。

事务边界：调用方持有 session。写方法只 flush，不 commit。
副作用：只改 ``calendar_overlays``。不写 ``resource_versions``，不推 ``sync_seq``。
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import get_clock
from meridian.core.errors import ConflictError, InvalidPayloadError, NotFoundError
from meridian.core.ids import new_uid
from meridian.db.models.calendar_overlay import CalendarOverlay
from meridian.db.types import OverlayKind, OverlayScope
from meridian.domain.events.schemas import RecurrenceScope
from meridian.domain.overlay.apply import apply_occurrences as apply_in_memory
from meridian.domain.overlay.repository import OverlayRepository
from meridian.domain.overlay.schemas import OverlayOccurrenceIn, OverlayOccurrenceOut, OverlayRow
from meridian.formats.ical.parse import parse as parse_ical
from meridian.formats.ical.serialize import serialize
from meridian.formats.ical.structure import CalComponent


class OverlayService:
    def __init__(self) -> None:
        self._repo = OverlayRepository()

    async def apply_occurrences(
        self,
        session: AsyncSession,
        user_id: int,
        occurrences: list[OverlayOccurrenceIn],
        *,
        start: datetime,
        end: datetime,
        collection_ids: list[int] | None = None,
    ) -> list[OverlayOccurrenceOut]:
        ids = collection_ids or sorted({item.collection_id for item in occurrences})
        rows = await self._repo.list_for_collections(session, user_id, ids)
        return apply_in_memory(occurrences, [_to_row(item) for item in rows], start=start, end=end)

    async def apply_component(
        self,
        session: AsyncSession,
        user_id: int,
        collection_id: int,
        uid: str,
        component: CalComponent,
        *,
        recurrence_id: str | None,
        instance_start: datetime | None,
    ) -> CalComponent:
        from meridian.domain.overlay.apply import apply_component, merge_patches, row_matches

        rows = [
            _to_row(item)
            for item in await self._repo.list_for_uid(session, user_id, collection_id, uid)
        ]
        if not rows:
            return component
        probe_start = instance_start or datetime(1970, 1, 1, tzinfo=UTC)
        probe = OverlayOccurrenceIn(
            collection_id=collection_id,
            uid=uid,
            resource_id=None,
            recurrence_id=recurrence_id,
            instance_start=probe_start,
            instance_end=probe_start,
        )
        matching = [
            row for row in rows if row.kind == OverlayKind.PATCH and row_matches(probe, row)
        ]
        merged, _rev = merge_patches(matching)
        if not merged:
            return component
        return apply_component(component, merged)

    async def collection_rev(self, session: AsyncSession, user_id: int, collection_id: int) -> int:
        return await self._repo.max_rev(session, user_id, collection_id)

    async def list_for_collection(
        self, session: AsyncSession, user_id: int, collection_id: int
    ) -> list[OverlayRow]:
        rows = await self._repo.list_for_collections(session, user_id, [collection_id])
        return [_to_row(item) for item in rows]

    async def list_adds_for_collection(
        self, session: AsyncSession, user_id: int, collection_id: int
    ) -> list[OverlayRow]:
        rows = await self.list_for_collection(session, user_id, collection_id)
        return [row for row in rows if row.kind == OverlayKind.ADD]

    async def synthesize_raw(
        self,
        session: AsyncSession,
        user_id: int,
        collection_id: int,
        uid: str,
        raw: str,
        *,
        default_tzid: str,
    ) -> tuple[str, int]:
        from meridian.domain.overlay.synthesize import apply_rows_to_calendar

        rows = await self.list_for_uid(session, user_id, collection_id, uid)
        rev = max((row.overlay_rev for row in rows), default=0)
        if not any(row.kind == OverlayKind.PATCH for row in rows):
            return raw, rev
        parsed = parse_ical(raw, default_tzid=default_tzid)
        tree = apply_rows_to_calendar(
            parsed.tree, rows, collection_id=collection_id, default_tzid=default_tzid
        )
        return serialize(tree).decode("utf-8"), rev

    async def synthesize_add(
        self,
        session: AsyncSession,
        user_id: int,
        row: OverlayRow,
        *,
        default_tzid: str,
    ) -> tuple[str, int]:
        from meridian.domain.overlay.synthesize import ics_from_add_patch

        dtstamp = row.updated_at or get_clock().now()
        raw = ics_from_add_patch(row.uid, row.patch, dtstamp=dtstamp)
        return await self.synthesize_raw(
            session,
            user_id,
            row.collection_id,
            row.uid,
            raw,
            default_tzid=default_tzid,
        )

    async def list_for_uid(
        self, session: AsyncSession, user_id: int, collection_id: int, uid: str
    ) -> list[OverlayRow]:
        rows = await self._repo.list_for_uid(session, user_id, collection_id, uid)
        return [_to_row(item) for item in rows]

    async def max_rev_for_uid(
        self, session: AsyncSession, user_id: int, collection_id: int, uid: str
    ) -> int:
        rows = await self.list_for_uid(session, user_id, collection_id, uid)
        return max((row.overlay_rev for row in rows), default=0)

    async def get_add_for_user_uid(
        self,
        session: AsyncSession,
        user_id: int,
        uid: str,
        *,
        component_type: str | None = None,
    ) -> OverlayRow | None:
        rows = [_to_row(item) for item in await self._repo.list_for_user_uid(session, user_id, uid)]
        adds = [row for row in rows if row.kind == OverlayKind.ADD]
        if component_type is not None:
            adds = [
                row
                for row in adds
                if str(row.patch.get("component_type") or "VEVENT") == component_type
            ]
        if not adds:
            return None
        collection_ids = {row.collection_id for row in adds}
        if len(adds) > 1 or len(collection_ids) > 1:
            raise ConflictError(
                "多个集合含有相同 UID，请改用数字 id",
                uid=uid,
                overlay_ids=[row.id for row in adds],
            )
        return adds[0]

    async def upsert_patch(
        self,
        session: AsyncSession,
        user_id: int,
        *,
        collection_id: int,
        uid: str,
        patch: dict[str, object],
        scope: RecurrenceScope = "all",
        recurrence_id: str | None = None,
        range_start: datetime | None = None,
        resource_id: int | None = None,
        component_type: str | None = None,
    ) -> OverlayRow:
        if not patch:
            raise InvalidPayloadError("覆盖层补丁不能为空")
        overlay_scope = OverlayScope(scope)
        _validate_window(overlay_scope, recurrence_id, range_start)
        row = await self._upsert(
            session,
            user_id,
            collection_id=collection_id,
            uid=uid,
            kind=OverlayKind.PATCH,
            scope=overlay_scope,
            recurrence_id=recurrence_id if overlay_scope == OverlayScope.THIS else None,
            range_start=range_start if overlay_scope == OverlayScope.THIS_AND_FUTURE else None,
            patch=patch,
            resource_id=resource_id,
        )
        _notify(session, user_id, component_type)
        return _to_row(row)

    async def hide(
        self,
        session: AsyncSession,
        user_id: int,
        *,
        collection_id: int,
        uid: str,
        scope: RecurrenceScope = "all",
        recurrence_id: str | None = None,
        range_start: datetime | None = None,
        resource_id: int | None = None,
        component_type: str | None = None,
    ) -> OverlayRow:
        overlay_scope = OverlayScope(scope)
        _validate_window(overlay_scope, recurrence_id, range_start)
        row = await self._upsert(
            session,
            user_id,
            collection_id=collection_id,
            uid=uid,
            kind=OverlayKind.HIDE,
            scope=overlay_scope,
            recurrence_id=recurrence_id if overlay_scope == OverlayScope.THIS else None,
            range_start=range_start if overlay_scope == OverlayScope.THIS_AND_FUTURE else None,
            patch={},
            resource_id=resource_id,
        )
        _notify(session, user_id, component_type)
        return _to_row(row)

    async def add(
        self,
        session: AsyncSession,
        user_id: int,
        *,
        collection_id: int,
        patch: dict[str, object],
        uid: str | None = None,
        resource_id: int | None = None,
        component_type: str = "VEVENT",
    ) -> OverlayRow:
        if "dtstart" not in patch:
            raise InvalidPayloadError("覆盖层新增需要 dtstart")
        payload = {**patch, "component_type": patch.get("component_type", component_type)}
        assigned = uid or new_uid()
        rev = await self._repo.next_rev(session)
        row = CalendarOverlay(
            user_id=user_id,
            collection_id=collection_id,
            uid=assigned,
            resource_id=resource_id,
            kind=OverlayKind.ADD,
            scope=OverlayScope.ALL,
            recurrence_id=None,
            range_start=None,
            patch=payload,
            overlay_rev=rev,
        )
        await self._repo.add(session, row)
        _notify(session, user_id, str(payload.get("component_type") or component_type))
        return _to_row(row)

    async def clear(
        self,
        session: AsyncSession,
        user_id: int,
        *,
        collection_id: int,
        uid: str,
        component_type: str | None = None,
    ) -> int:
        deleted = await self._repo.delete_for_uid(session, user_id, collection_id, uid)
        if deleted == 0:
            raise NotFoundError("覆盖层不存在", uid=uid)
        _notify(session, user_id, component_type)
        return deleted

    async def _upsert(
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
        patch: dict[str, object],
        resource_id: int | None,
    ) -> CalendarOverlay:
        from sqlalchemy.exc import IntegrityError
        from sqlalchemy.orm.attributes import flag_modified

        existing = await self._repo.get_window(
            session,
            user_id,
            collection_id=collection_id,
            uid=uid,
            kind=kind,
            scope=scope,
            recurrence_id=recurrence_id,
            range_start=range_start,
        )
        rev = await self._repo.next_rev(session)
        if existing is None:
            row = CalendarOverlay(
                user_id=user_id,
                collection_id=collection_id,
                uid=uid,
                resource_id=resource_id,
                kind=kind,
                scope=scope,
                recurrence_id=recurrence_id,
                range_start=range_start,
                patch=patch,
                overlay_rev=rev,
            )
            try:
                async with session.begin_nested():
                    return await self._repo.add(session, row)
            except IntegrityError:
                # 并发或 get_window 漏检：落到同窗 merge，避免裸 500（GitLab #41）
                existing = await self._repo.get_window(
                    session,
                    user_id,
                    collection_id=collection_id,
                    uid=uid,
                    kind=kind,
                    scope=scope,
                    recurrence_id=recurrence_id,
                    range_start=range_start,
                )
                if existing is None:
                    raise ConflictError("覆盖层窗口冲突", uid=uid) from None
                rev = await self._repo.next_rev(session)
        if kind == OverlayKind.PATCH:
            base = existing.patch if isinstance(existing.patch, dict) else {}
            existing.patch = {**base, **patch}
            if hasattr(existing, "_sa_instance_state"):
                flag_modified(existing, "patch")
        elif kind == OverlayKind.HIDE:
            existing.patch = {}
            if hasattr(existing, "_sa_instance_state"):
                flag_modified(existing, "patch")
        existing.resource_id = resource_id if resource_id is not None else existing.resource_id
        existing.overlay_rev = rev
        await session.flush()
        # onupdate 会 expire updated_at；同步读会 MissingGreenlet
        await session.refresh(existing, attribute_names=["updated_at"])
        return existing


def _to_row(row: CalendarOverlay) -> OverlayRow:
    return OverlayRow(
        id=row.id,
        collection_id=row.collection_id,
        uid=row.uid,
        resource_id=row.resource_id,
        kind=OverlayKind(row.kind),
        scope=OverlayScope(row.scope),
        recurrence_id=row.recurrence_id,
        range_start=row.range_start,
        patch=dict(row.patch or {}),
        overlay_rev=row.overlay_rev,
        updated_at=row.updated_at,
    )


def _validate_window(
    scope: OverlayScope, recurrence_id: str | None, range_start: datetime | None
) -> None:
    if scope == OverlayScope.THIS and not recurrence_id:
        # 非重复事件：recurrence_id 允许空，表示整条资源这一次。
        return
    if scope == OverlayScope.THIS_AND_FUTURE and range_start is None:
        raise InvalidPayloadError("this_and_future 需要 range_start")


def _notify(session: AsyncSession, user_id: int, component_type: str | None) -> None:
    from meridian.domain.resources.service import queue_live_notify

    if component_type == "VTODO":
        queue_live_notify(session, user_id, "tasks")
        return
    if component_type == "VEVENT":
        queue_live_notify(session, user_id, "events")
        return
    queue_live_notify(session, user_id, "events", "tasks")
