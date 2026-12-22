"""只读日历覆盖层。独立表，不走 ResourceService.put。

事务边界：调用方持有 session。写方法只 flush，不 commit。
副作用：更改 ``calendar_overlays`` 和短期撤销标记。
不写 ``resource_versions``，不推 ``sync_seq``。
"""

from __future__ import annotations

import base64
import json
from dataclasses import replace
from datetime import datetime
from typing import Any, cast

from itsdangerous import BadSignature, URLSafeTimedSerializer
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.errors import ConflictError, InvalidPayloadError, NotFoundError
from meridian.core.ids import new_uid
from meridian.db.models.calendar_overlay import CalendarOverlay
from meridian.db.models.resource import DavResource
from meridian.db.types import OverlayKind, OverlayScope, SourceType
from meridian.domain.collections.service import CollectionService
from meridian.domain.events.schemas import RecurrenceScope
from meridian.domain.overlay.apply import apply_component_rows, view_etag
from meridian.domain.overlay.apply import apply_occurrences as apply_in_memory
from meridian.domain.overlay.repository import OverlayRepository
from meridian.domain.overlay.schemas import (
    OverlayOccurrenceIn,
    OverlayOccurrenceOut,
    OverlayRow,
    OverlayView,
)
from meridian.domain.overlay.synthesize import synthesize_add_row, synthesize_calendar
from meridian.formats.ical.structure import CalComponent
from meridian.sync.credentials import decrypt_secret, encrypt_secret

_UNDO_SALT = b"meridian.overlay-undo"


def encode_undo(snapshot: dict[str, object], secret: str) -> str:
    """加密并签发短期撤销令牌。"""
    blob = encrypt_secret(json.dumps(snapshot), app_secret=secret, salt=_UNDO_SALT, info=_UNDO_SALT)
    payload = base64.urlsafe_b64encode(blob).decode("ascii")
    return URLSafeTimedSerializer(secret, salt="overlay-undo-v1").dumps(payload)


def decode_undo(token: str, secret: str) -> dict[str, object]:
    """校验限时令牌并解密快照。"""
    try:
        payload = URLSafeTimedSerializer(secret, salt="overlay-undo-v1").loads(token, max_age=300)
        blob = base64.urlsafe_b64decode(payload.encode("ascii"))
        result = json.loads(
            decrypt_secret(blob, app_secret=secret, salt=_UNDO_SALT, info=_UNDO_SALT)
        )
        if not isinstance(result, dict):
            raise ValueError
        return result
    except (BadSignature, ValueError, TypeError, AttributeError):
        raise InvalidPayloadError("撤销令牌无效或已过期") from None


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
        views = await self.views_for_collections(session, user_id, ids)
        rows = [row for view in views.values() for row in view.rows]
        result = apply_in_memory(occurrences, rows, start=start, end=end)
        return [
            replace(item, overlay_rev=view.revision, view_etag=view_etag(item.etag, view.revision))
            if (view := views.get((item.collection_id, item.uid))) is not None
            else item
            for item in result
        ]

    async def views_for_collections(
        self,
        session: AsyncSession,
        user_id: int,
        collection_ids: list[int],
        *,
        uid: str | None = None,
    ) -> dict[tuple[int, str], OverlayView]:
        """批量读取同一快照，修订号适用于 UID 的全部实例。"""
        views: dict[tuple[int, str], OverlayView] = {}
        for collection_id, row_uid, row, revision in await self._repo.view_rows(
            session, user_id, collection_ids, uid=uid
        ):
            view = views.setdefault((collection_id, row_uid), OverlayView())
            if row is not None:
                view.rows.append(_to_row(row))
                revision = max(revision, row.overlay_rev)
            view.revision = max(view.revision, revision)
        return views

    async def view_for_uid(
        self, session: AsyncSession, user_id: int, collection_id: int, uid: str
    ) -> OverlayView:
        """读取单个 UID 的覆盖快照。"""
        views = await self.views_for_collections(session, user_id, [collection_id], uid=uid)
        return views.get((collection_id, uid), OverlayView())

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
        rows = await self.list_for_uid(session, user_id, collection_id, uid)
        return apply_component_rows(
            component,
            rows,
            collection_id,
            uid,
            recurrence_id=recurrence_id,
            instance_start=instance_start,
        )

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
        view = await self.view_for_uid(session, user_id, collection_id, uid)
        return synthesize_calendar(raw, collection_id, view.rows, default_tzid), view.revision

    async def synthesize_add(
        self,
        session: AsyncSession,
        user_id: int,
        row: OverlayRow,
        *,
        default_tzid: str,
    ) -> tuple[str, int]:
        view = await self.view_for_uid(session, user_id, row.collection_id, row.uid)
        add = next((item for item in view.rows if item.id == row.id), None)
        if add is None:
            raise NotFoundError("资源不存在", uid=row.uid)
        return synthesize_add_row(add, view.rows, default_tzid), view.revision

    async def list_for_uid(
        self, session: AsyncSession, user_id: int, collection_id: int, uid: str
    ) -> list[OverlayRow]:
        rows = await self._repo.list_for_uid(session, user_id, collection_id, uid)
        return [_to_row(item) for item in rows]

    async def max_rev_for_uid(
        self, session: AsyncSession, user_id: int, collection_id: int, uid: str
    ) -> int:
        view = await self.view_for_uid(session, user_id, collection_id, uid)
        return view.revision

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
        await self.lock_collection(session, user_id, collection_id)
        await self._invalidate_undo(session, user_id, collection_id, assigned)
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
        add_only: bool = False,
    ) -> int:
        await self.lock_collection(session, user_id, collection_id)
        await self._invalidate_undo(session, user_id, collection_id, uid)
        deleted = await self._repo.delete_for_uid(
            session, user_id, collection_id, uid, add_only=add_only
        )
        if deleted == 0:
            raise NotFoundError("覆盖层不存在", uid=uid)
        rev = await self._repo.next_rev(session)
        await self._repo.record_collection_rev(session, user_id, collection_id, rev)
        await self._repo.record_uid_rev(session, user_id, collection_id, uid, rev)
        _notify(session, user_id, component_type)
        return deleted

    async def lock_collection(
        self, session: AsyncSession, user_id: int, collection_id: int
    ) -> None:
        """串行化同一集合的覆盖写入，确保修订号按事务提交顺序可见。"""
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"overlay-collection:{user_id}:{collection_id}"},
        )

    async def _invalidate_undo(
        self, session: AsyncSession, user_id: int, collection_id: int, uid: str
    ) -> None:
        await session.execute(
            text(
                "DELETE FROM calendar_overlay_undo WHERE user_id=:user_id "
                "AND collection_id=:collection_id AND uid=:uid"
            ),
            {"user_id": user_id, "collection_id": collection_id, "uid": uid},
        )

    async def clear_selected(
        self,
        session: AsyncSession,
        user_id: int,
        *,
        collection_id: int,
        uid: str,
        component_type: str,
        scope: str,
        recurrence_id: str | None,
        range_start: datetime | None,
        fields: list[str] | None,
        overlay_id: int | None = None,
    ) -> dict[str, object]:
        """按窗口和字段恢复，并返回供短期撤销的快照。"""
        from meridian.domain.overlay.patch import OVERLAY_PATCH_FIELDS

        if fields is not None and (not fields or set(fields) - set(OVERLAY_PATCH_FIELDS)):
            raise InvalidPayloadError("覆盖层字段无效")
        # 时间值与时区、类型共同构成一个值，避免恢复后出现无效区间。
        if fields is not None and set(fields) & {"dtstart", "dtend", "due", "tzid", "time_type"}:
            fields = list(set(fields) | {"dtstart", "dtend", "due", "tzid", "time_type"})
        if (
            component_type == "VTODO"
            and fields is not None
            and set(fields) & {"status", "percent_complete", "completed"}
        ):
            fields = list(set(fields) | {"status", "percent_complete", "completed"})
        await self.lock_collection(session, user_id, collection_id)
        rows = await self._repo.list_for_uid(session, user_id, collection_id, uid)
        snapshot: list[dict[str, object]] = []
        for row in rows:
            matches = scope == "all" or (
                row.scope == scope
                and (
                    (scope == "this" and row.recurrence_id == recurrence_id)
                    or (scope == "this_and_future" and row.range_start == range_start)
                )
            )
            # ADD 是新增项的原文，字段恢复和覆盖撤销均保留该行及其评论。
            if (
                not matches
                or row.kind == OverlayKind.ADD
                or (overlay_id is not None and row.id != overlay_id)
            ):
                continue
            patch = {}
            if fields is not None:
                if row.kind != OverlayKind.PATCH:
                    continue
                patch = {key: value for key, value in row.patch.items() if key not in fields}
                if patch == row.patch:
                    continue
            snapshot.append(
                {
                    "id": row.id,
                    "resource_id": row.resource_id,
                    "kind": row.kind,
                    "scope": row.scope,
                    "recurrence_id": row.recurrence_id,
                    "range_start": row.range_start.isoformat() if row.range_start else None,
                    "patch": dict(row.patch),
                    "overlay_rev": row.overlay_rev,
                }
            )
            if patch:
                row.patch = patch
            else:
                await session.delete(row)
        if not snapshot:
            raise NotFoundError("覆盖层不存在", uid=uid)
        await session.flush()
        rev = await self._repo.next_rev(session)
        await self._repo.record_collection_rev(session, user_id, collection_id, rev)
        await self._repo.record_uid_rev(session, user_id, collection_id, uid, rev)
        await session.execute(
            text(
                "DELETE FROM calendar_overlay_undo WHERE ctid IN "
                "(SELECT ctid FROM calendar_overlay_undo WHERE created_at < now() - interval '5 minutes' "
                "FOR UPDATE SKIP LOCKED)"
            )
        )
        await session.execute(
            text(
                "INSERT INTO calendar_overlay_undo (user_id,collection_id,uid,revision) "
                "VALUES (:user_id,:collection_id,:uid,:rev) "
                "ON CONFLICT (user_id,collection_id,uid) DO UPDATE "
                "SET revision=EXCLUDED.revision, created_at=now()"
            ),
            {"user_id": user_id, "collection_id": collection_id, "uid": uid, "rev": rev},
        )
        _notify(session, user_id, component_type)
        return {
            "user_id": user_id,
            "collection_id": collection_id,
            "uid": uid,
            "component_type": component_type,
            "rows": snapshot,
            "rev": rev,
        }

    async def restore_hidden(
        self,
        session: AsyncSession,
        user_id: int,
        overlay_id: int,
        *,
        component_type: str,
    ) -> dict[str, object]:
        """按隐藏行恢复，包括来源已删除的孤儿覆盖层。"""
        row = await session.scalar(
            select(CalendarOverlay).where(
                CalendarOverlay.id == overlay_id,
                CalendarOverlay.user_id == user_id,
                CalendarOverlay.kind == OverlayKind.HIDE,
            )
        )
        if row is None:
            raise NotFoundError("隐藏项不存在")
        collection = await CollectionService().get_owned(session, user_id, row.collection_id)
        if (
            collection.source_type == SourceType.LOCAL
            or component_type not in collection.supported_components
        ):
            raise NotFoundError("隐藏项不存在")
        resource = await session.scalar(
            select(DavResource).where(
                DavResource.collection_id == row.collection_id,
                DavResource.uid == row.uid,
                DavResource.deleted_at.is_(None),
            )
        )
        if resource is not None:
            if resource.component_type != component_type:
                raise NotFoundError("隐藏项不存在")
        elif len(collection.supported_components) != 1:
            raise ConflictError("来源已删除，无法确定隐藏项的组件类型")
        return await self.clear_selected(
            session,
            user_id,
            collection_id=row.collection_id,
            uid=row.uid,
            component_type=component_type,
            scope=row.scope,
            recurrence_id=row.recurrence_id,
            range_start=row.range_start,
            fields=None,
            overlay_id=overlay_id,
        )

    async def undo_clear(
        self,
        session: AsyncSession,
        user_id: int,
        snapshot: dict[str, object],
        *,
        component_type: str,
    ) -> None:
        """撤销恢复；任何后续覆盖层写入都会使令牌失效。"""
        if snapshot.get("user_id") != user_id or snapshot.get("component_type") != component_type:
            raise InvalidPayloadError("撤销令牌无效")
        collection_id = int(cast(Any, snapshot["collection_id"]))
        uid = str(snapshot["uid"])
        collection = await CollectionService().get_owned(session, user_id, collection_id)
        if collection.source_type == SourceType.LOCAL:
            raise ConflictError("日历已不再是只读来源")
        await self.lock_collection(session, user_id, collection_id)
        current_rev = await session.scalar(
            text(
                "SELECT revision FROM calendar_overlay_undo WHERE user_id=:user_id "
                "AND collection_id=:collection_id AND uid=:uid AND created_at >= now() - interval '5 minutes'"
            ),
            {"user_id": user_id, "collection_id": collection_id, "uid": uid},
        )
        if current_rev != snapshot["rev"]:
            raise ConflictError("覆盖层已发生变化，无法撤销")
        await self._invalidate_undo(session, user_id, collection_id, uid)
        current = {
            row.id: row
            for row in await self._repo.list_for_uid(session, user_id, collection_id, uid)
        }
        for saved in cast(list[dict[str, Any]], snapshot["rows"]):
            current_row = current.get(saved["id"])
            if current_row is not None:
                current_row.patch = saved["patch"]
                continue
            start = saved["range_start"]
            resource_id = saved["resource_id"]
            if resource_id is not None and await session.get(DavResource, resource_id) is None:
                resource_id = None
            session.add(
                CalendarOverlay(
                    id=saved["id"],
                    user_id=user_id,
                    collection_id=collection_id,
                    uid=uid,
                    resource_id=resource_id,
                    kind=saved["kind"],
                    scope=saved["scope"],
                    recurrence_id=saved["recurrence_id"],
                    range_start=datetime.fromisoformat(start) if start else None,
                    patch=saved["patch"],
                    overlay_rev=saved["overlay_rev"],
                )
            )
        await session.flush()
        # 窗口合并沿用原优先级，但对外视图需要新的修订号。
        rev = await self._repo.next_rev(session)
        await self._repo.record_collection_rev(session, user_id, collection_id, rev)
        await self._repo.record_uid_rev(session, user_id, collection_id, uid, rev)
        _notify(session, user_id, component_type)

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

        await self.lock_collection(session, user_id, collection_id)
        await self._invalidate_undo(session, user_id, collection_id, uid)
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
