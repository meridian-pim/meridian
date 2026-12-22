"""VTODO 结构化写入。

事务边界：调用方持有 session。写方法只 flush，不 commit。
副作用经 ResourceService.put / delete（本地可写）或 OverlayService（只读集合 sidecar）。
不写只读集合的 raw_data，不进 resource_versions，不推高 sync_seq。
"""

from __future__ import annotations

from dataclasses import replace

from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import Clock, get_clock
from meridian.core.errors import InvalidPayloadError
from meridian.core.ids import new_rest_href, new_uid
from meridian.db.models.collection import DavCollection
from meridian.db.models.resource import DavResource
from meridian.db.types import ComponentType, SourceType
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import CollectionService
from meridian.domain.events.service import user_tzid
from meridian.domain.events.write import (
    _validate_scope,
    assert_overlay_allowed,
    lock_overlay_target,
    overlay_put_result,
    overlay_result_for_target,
    owned_calendar,
    range_start_from_recurrence_id,
    writable_calendar,
)
from meridian.domain.overlay.patch import partial_to_overlay_patch, task_fields_to_overlay_patch
from meridian.domain.overlay.resolve import CalendarTarget, resolve_calendar_target
from meridian.domain.overlay.service import OverlayService
from meridian.domain.resources.schemas import PutResult, WriteMeta
from meridian.domain.resources.service import ResourceService
from meridian.domain.tasks.schemas import (
    PartialTaskFields,
    RecurrenceScope,
    SplitResult,
    TaskFields,
)
from meridian.formats.ical.from_fields import from_task_fields
from meridian.formats.ical.parse import parse
from meridian.formats.ical.recurrence import format_recurrence_id
from meridian.formats.ical.recurrence_edit import (
    delete_this,
    split_this_and_future,
    truncate_this_and_future,
    update_all,
    update_this,
)


class TaskWriteService:
    def __init__(self, runtime: RuntimeSettings, clock: Clock | None = None) -> None:
        self._runtime = runtime
        self._clock = clock or get_clock()
        self._collections = CollectionService()
        self._resources = ResourceService(runtime, clock)
        self._overlay = OverlayService()

    async def create(
        self,
        session: AsyncSession,
        user_id: int,
        collection_id: int,
        fields: TaskFields,
        meta: WriteMeta,
        *,
        uid: str | None = None,
    ) -> PutResult:
        """从结构化字段创建 VTODO。

        事务边界：调用方持有 session；只 flush，不 commit。
        副作用：本地 ResourceService.put；只读 OverlayService.add。
        """
        collection = await owned_calendar(
            self._collections, session, user_id, collection_id, ComponentType.VTODO
        )
        if collection.source_type == SourceType.LOCAL:
            self._collections.assert_writable(collection)
            effective_uid = uid or new_uid()
            href = new_rest_href()
            raw = from_task_fields(fields, uid=effective_uid, dtstamp=self._clock.now())
            return await self._resources.put(
                session,
                collection_id=collection.id,
                href=href,
                raw_data=raw,
                meta=meta,
            )
        assert_overlay_allowed(self._collections, collection, meta)
        row = await self._overlay.add(
            session,
            user_id,
            collection_id=collection.id,
            patch=task_fields_to_overlay_patch(fields),
            component_type=ComponentType.VTODO,
        )
        return overlay_put_result(
            uid=row.uid,
            overlay_rev=row.overlay_rev,
            component_type=ComponentType.VTODO,
            created=True,
        )

    async def update(
        self,
        session: AsyncSession,
        user_id: int,
        resource_id: int | str,
        fields: PartialTaskFields,
        meta: WriteMeta,
        scope: RecurrenceScope = "all",
        recurrence_id: str | None = None,
    ) -> PutResult | SplitResult:
        """PATCH 已有 VTODO；scope=this_and_future 时本地拆成两条资源，只读走覆盖窗口。

        事务边界：调用方持有 session；只 flush，不 commit。
        副作用：本地一次或两次 ResourceService.put；只读 OverlayService.upsert_patch。
        """
        target = await self._target(session, user_id, resource_id)
        _validate_scope(scope, recurrence_id)
        if not target.is_local:
            assert_overlay_allowed(self._collections, target.collection, meta)
            return await self._overlay_update(
                session, user_id, target, fields, meta, scope, recurrence_id
            )
        if target.resource is None:
            raise InvalidPayloadError("不是 VTODO", resource_id=resource_id)
        resource = target.resource
        collection = target.collection
        self._collections.assert_writable(collection)
        tzid = await user_tzid(session, user_id, self._runtime.users.default_tzid)
        now = self._clock.now()
        raw = resource.raw_data
        if scope == "all":
            updated = update_all(raw, fields)
            return await self._put_existing(session, collection, resource, updated, meta)
        if recurrence_id is None:
            raise InvalidPayloadError("重复编辑需要 recurrence_id", scope=scope)
        if scope == "this":
            updated = update_this(raw, recurrence_id, fields, dtstamp=now, default_tzid=tzid)
            return await self._put_existing(session, collection, resource, updated, meta)
        split = split_this_and_future(
            raw,
            recurrence_id,
            fields,
            new_uid=new_uid(),
            dtstamp=now,
            default_tzid=tzid,
        )
        original = await self._put_existing(session, collection, resource, split.old_raw, meta)
        created = await self._resources.put(
            session,
            collection_id=collection.id,
            href=new_rest_href(),
            raw_data=split.new_raw,
            meta=replace(meta, if_match=None),
        )
        return SplitResult(original=original, created=created)

    async def delete(
        self,
        session: AsyncSession,
        user_id: int,
        resource_id: int | str,
        meta: WriteMeta,
        scope: RecurrenceScope = "all",
        recurrence_id: str | None = None,
    ) -> PutResult | int:
        """删除整条待办，或按范围排除 / 截断重复实例。

        事务边界：调用方持有 session；只 flush，不 commit。
        副作用：本地 ResourceService.delete 或 put；只读原文 OverlayService.hide；
        overlay-add 没有原文，DELETE 与 CalDAV 一样走 OverlayService.clear。
        """
        target = await self._target(session, user_id, resource_id)
        _validate_scope(scope, recurrence_id)
        if not target.is_local:
            assert_overlay_allowed(self._collections, target.collection, meta)
            return await self._overlay_delete(session, user_id, target, meta, scope, recurrence_id)
        if target.resource is None:
            raise InvalidPayloadError("不是 VTODO", resource_id=resource_id)
        resource = target.resource
        collection = target.collection
        self._collections.assert_writable(collection)
        tzid = await user_tzid(session, user_id, self._runtime.users.default_tzid)
        if scope == "all":
            return await self._resources.delete(session, resource_id=resource.id, meta=meta)
        if recurrence_id is None:
            raise InvalidPayloadError("重复编辑需要 recurrence_id", scope=scope)
        parsed = parse(resource.raw_data, default_tzid=tzid)
        if scope == "this":
            if not parsed.is_recurring:
                return await self._resources.delete(session, resource_id=resource.id, meta=meta)
            updated = delete_this(resource.raw_data, recurrence_id, default_tzid=tzid)
            return await self._put_existing(session, collection, resource, updated, meta)
        if format_recurrence_id(parsed.span.start) == recurrence_id:
            return await self._resources.delete(session, resource_id=resource.id, meta=meta)
        updated = truncate_this_and_future(
            resource.raw_data,
            recurrence_id,
            dtstamp=self._clock.now(),
            default_tzid=tzid,
        )
        return await self._put_existing(session, collection, resource, updated, meta)

    async def complete(
        self,
        session: AsyncSession,
        user_id: int,
        resource_id: int | str,
        meta: WriteMeta,
        scope: RecurrenceScope = "all",
        recurrence_id: str | None = None,
    ) -> PutResult | SplitResult:
        """将待办标为完成：STATUS:COMPLETED、PERCENT-COMPLETE:100、COMPLETED 时间戳。

        事务边界：调用方持有 session；只 flush，不 commit。
        副作用：同 update。
        """
        fields = PartialTaskFields(
            status="COMPLETED",
            percent_complete=100,
            completed=self._clock.now(),
        )
        return await self.update(
            session,
            user_id,
            resource_id,
            fields,
            meta,
            scope=scope,
            recurrence_id=recurrence_id,
        )

    async def move(
        self,
        session: AsyncSession,
        user_id: int,
        resource_id: int | str,
        dest_collection_id: int,
        meta: WriteMeta,
    ) -> PutResult:
        """把 VTODO 移到另一本可写日历。UID 与 href 不变。

        事务边界：调用方持有 session；只 flush，不 commit。
        副作用：ResourceService.move。
        """
        target = await self._target(session, user_id, resource_id)
        if not target.is_local or target.resource is None:
            raise InvalidPayloadError("只读日历上的待办不能移动，请复制到本地日历")
        dest = await writable_calendar(
            self._collections, session, user_id, dest_collection_id, ComponentType.VTODO
        )
        return await self._resources.move(
            session,
            resource_id=target.resource.id,
            dest_collection_id=dest.id,
            meta=meta,
        )

    async def clear_overlay(
        self,
        session: AsyncSession,
        user_id: int,
        resource_id: int | str,
        meta: WriteMeta,
        *,
        scope: RecurrenceScope | None = None,
        recurrence_id: str | None = None,
        fields: list[str] | None = None,
    ) -> dict[str, object] | None:
        """恢复所选覆盖层；未指定范围时兼容旧的整 UID 清除。"""
        target = await self._target(session, user_id, resource_id)
        assert_overlay_allowed(self._collections, target.collection, meta)
        await lock_overlay_target(self._overlay, session, user_id, target, meta)
        if scope is None:
            if recurrence_id is not None or fields is not None:
                raise InvalidPayloadError("恢复字段或实例时必须指定范围")
            await self._overlay.clear(
                session,
                user_id,
                collection_id=target.collection_id,
                uid=target.uid,
                component_type=ComponentType.VTODO,
            )
            return None
        _validate_scope(scope, recurrence_id)
        anchor = (
            range_start_from_recurrence_id(recurrence_id, canonical=True)
            if recurrence_id is not None
            else None
        )
        return await self._overlay.clear_selected(
            session,
            user_id,
            collection_id=target.collection_id,
            uid=target.uid,
            component_type=ComponentType.VTODO,
            scope=scope,
            recurrence_id=recurrence_id,
            range_start=anchor if scope == "this_and_future" else None,
            fields=fields,
        )

    async def _put_existing(
        self,
        session: AsyncSession,
        collection: DavCollection,
        resource: DavResource,
        raw: str | bytes,
        meta: WriteMeta,
    ) -> PutResult:
        return await self._resources.put(
            session,
            collection_id=collection.id,
            href=resource.href,
            raw_data=raw,
            meta=meta,
        )

    async def _target(
        self, session: AsyncSession, user_id: int, resource_ref: int | str
    ) -> CalendarTarget:
        return await resolve_calendar_target(
            session,
            user_id,
            resource_ref,
            ComponentType.VTODO,
            resources=self._resources,
            collections=self._collections,
            overlay=self._overlay,
        )

    async def _overlay_update(
        self,
        session: AsyncSession,
        user_id: int,
        target: CalendarTarget,
        fields: PartialTaskFields,
        meta: WriteMeta,
        scope: RecurrenceScope,
        recurrence_id: str | None,
    ) -> PutResult:
        patch = partial_to_overlay_patch(fields)
        await lock_overlay_target(self._overlay, session, user_id, target, meta)
        range_start = (
            range_start_from_recurrence_id(recurrence_id) if scope == "this_and_future" else None
        )
        row = await self._overlay.upsert_patch(
            session,
            user_id,
            collection_id=target.collection_id,
            uid=target.uid,
            patch=patch,
            scope=scope,
            recurrence_id=recurrence_id if scope == "this" else None,
            range_start=range_start,
            resource_id=None if target.resource is None else target.resource.id,
            component_type=ComponentType.VTODO,
        )
        return overlay_result_for_target(target, row.overlay_rev)

    async def _overlay_delete(
        self,
        session: AsyncSession,
        user_id: int,
        target: CalendarTarget,
        meta: WriteMeta,
        scope: RecurrenceScope,
        recurrence_id: str | None,
    ) -> PutResult:
        """overlay-add 没有远端原文可藏，DELETE 清掉 sidecar；原文只读待办才 hide。"""
        if target.is_overlay_add:
            await lock_overlay_target(self._overlay, session, user_id, target, meta)
            await self._overlay.clear(
                session,
                user_id,
                collection_id=target.collection_id,
                uid=target.uid,
                component_type=ComponentType.VTODO,
            )
            return overlay_result_for_target(target, 0)
        return await self._overlay_hide(session, user_id, target, meta, scope, recurrence_id)

    async def _overlay_hide(
        self,
        session: AsyncSession,
        user_id: int,
        target: CalendarTarget,
        meta: WriteMeta,
        scope: RecurrenceScope,
        recurrence_id: str | None,
    ) -> PutResult:
        await lock_overlay_target(self._overlay, session, user_id, target, meta)
        range_start = (
            range_start_from_recurrence_id(recurrence_id) if scope == "this_and_future" else None
        )
        row = await self._overlay.hide(
            session,
            user_id,
            collection_id=target.collection_id,
            uid=target.uid,
            scope=scope,
            recurrence_id=recurrence_id if scope == "this" else None,
            range_start=range_start,
            resource_id=None if target.resource is None else target.resource.id,
            component_type=ComponentType.VTODO,
        )
        return overlay_result_for_target(target, row.overlay_rev)
