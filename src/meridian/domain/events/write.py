"""VEVENT 结构化写入。

事务边界：调用方持有 session。写方法只 flush，不 commit。
副作用经 ResourceService.put / delete（本地可写）或 OverlayService（只读集合 sidecar）。
不写只读集合的 raw_data，不进 resource_versions，不推高 sync_seq。
"""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import Clock, get_clock
from meridian.core.errors import (
    InvalidPayloadError,
    NotFoundError,
    PreconditionFailedError,
    UnsupportedComponentError,
)
from meridian.core.hashing import parse_etag_list
from meridian.core.ids import new_rest_href, new_uid
from meridian.db.models.collection import DavCollection
from meridian.db.models.resource import DavResource
from meridian.db.types import CollectionType, ComponentType, SourceType
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import CollectionService
from meridian.domain.events.schemas import (
    EventFields,
    PartialEventFields,
    RecurrenceScope,
    SplitResult,
)
from meridian.domain.events.service import user_tzid
from meridian.domain.overlay.apply import view_etag
from meridian.domain.overlay.patch import event_fields_to_overlay_patch, partial_to_overlay_patch
from meridian.domain.overlay.resolve import CalendarTarget, resolve_calendar_target
from meridian.domain.overlay.service import OverlayService
from meridian.domain.resources.repository import ResourceRepository
from meridian.domain.resources.schemas import PutResult, WriteMeta
from meridian.domain.resources.service import ResourceService
from meridian.formats.ical.from_fields import format_utc_dtstamp, from_event_fields
from meridian.formats.ical.parse import parse
from meridian.formats.ical.recurrence import format_recurrence_id
from meridian.formats.ical.recurrence_edit import (
    delete_this,
    split_this_and_future,
    truncate_this_and_future,
    update_all,
    update_this,
)
from meridian.formats.ical.serialize import serialize
from meridian.formats.ical.structure import CalComponent


class EventWriteService:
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
        fields: EventFields,
        meta: WriteMeta,
        *,
        uid: str | None = None,
    ) -> PutResult:
        """从结构化字段创建 VEVENT。

        事务边界：调用方持有 session；只 flush，不 commit。
        副作用：本地走 ResourceService.put；只读集合走 OverlayService.add。
        """
        collection = await owned_calendar(
            self._collections, session, user_id, collection_id, ComponentType.VEVENT
        )
        if collection.source_type == SourceType.LOCAL:
            self._collections.assert_writable(collection)
            effective_uid = uid or new_uid()
            href = new_rest_href()
            raw = from_event_fields(fields, uid=effective_uid, dtstamp=self._clock.now())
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
            patch=event_fields_to_overlay_patch(fields),
            component_type=ComponentType.VEVENT,
        )
        return overlay_put_result(
            uid=row.uid,
            overlay_rev=row.overlay_rev,
            component_type=ComponentType.VEVENT,
            created=True,
        )

    async def update(
        self,
        session: AsyncSession,
        user_id: int,
        resource_id: int | str,
        fields: PartialEventFields,
        meta: WriteMeta,
        scope: RecurrenceScope = "all",
        recurrence_id: str | None = None,
    ) -> PutResult | SplitResult:
        """PATCH 已有 VEVENT；scope=this_and_future 时本地拆成两条资源，只读走覆盖窗口。

        事务边界：调用方持有 session；只 flush，不 commit。
        副作用：本地一次或两次 ResourceService.put；只读 OverlayService.upsert_patch。
        """
        target = await self._target(session, user_id, resource_id, ComponentType.VEVENT)
        _validate_scope(scope, recurrence_id)
        if not target.is_local:
            assert_overlay_allowed(self._collections, target.collection, meta)
            return await self._overlay_update(
                session, user_id, target, fields, meta, scope, recurrence_id
            )
        if target.resource is None:
            raise InvalidPayloadError("不是 VEVENT", resource_id=resource_id)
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
        """删除整条资源，或按范围排除 / 截断重复实例。

        事务边界：调用方持有 session；只 flush，不 commit。
        副作用：本地 ResourceService.delete 或 put；只读原文 OverlayService.hide；
        overlay-add 没有原文，DELETE 与 CalDAV 一样走 OverlayService.clear。
        """
        target = await self._target(session, user_id, resource_id, ComponentType.VEVENT)
        _validate_scope(scope, recurrence_id)
        if not target.is_local:
            assert_overlay_allowed(self._collections, target.collection, meta)
            return await self._overlay_delete(session, user_id, target, meta, scope, recurrence_id)
        if target.resource is None:
            raise InvalidPayloadError("不是 VEVENT", resource_id=resource_id)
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

    async def copy_to_calendar(
        self,
        session: AsyncSession,
        user_id: int,
        resource_id: int,
        dest_collection_id: int,
        meta: WriteMeta,
    ) -> PutResult:
        """把已有 VEVENT 复制到本地可写日历，分配新 UID。源资源不变。

        事务边界：调用方持有 session；只 flush，不 commit。
        副作用：ResourceService.put 写入目标集合（不含 external_*）。
        """
        resource = await self._resources.get_owned(
            session, user_id, resource_id, include_deleted=False
        )
        if resource.component_type != ComponentType.VEVENT:
            raise InvalidPayloadError("不是 VEVENT", resource_id=resource_id)
        dest = await self._writable_calendar(
            session, user_id, dest_collection_id, ComponentType.VEVENT
        )
        tzid = await user_tzid(session, user_id, self._runtime.users.default_tzid)
        parsed = parse(resource.raw_data, default_tzid=tzid)
        uid = new_uid()
        _replace_uids(parsed.tree, uid)
        parsed.master.replace("DTSTAMP", format_utc_dtstamp(self._clock.now()))
        raw = serialize(parsed.tree)
        return await self._resources.put(
            session,
            collection_id=dest.id,
            href=new_rest_href(),
            raw_data=raw,
            meta=meta,
        )

    async def move(
        self,
        session: AsyncSession,
        user_id: int,
        resource_id: int | str,
        dest_collection_id: int,
        meta: WriteMeta,
    ) -> PutResult:
        """把 VEVENT 移到另一本可写日历。UID 与 href 不变。

        事务边界：调用方持有 session；只 flush，不 commit。
        副作用：ResourceService.move（两边 collection_changes、投影 collection_id、history）。
        """
        target = await self._target(session, user_id, resource_id, ComponentType.VEVENT)
        if not target.is_local or target.resource is None:
            raise InvalidPayloadError("只读日历上的事件不能移动，请复制到本地日历")
        dest = await self._writable_calendar(
            session, user_id, dest_collection_id, ComponentType.VEVENT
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
        target = await self._target(session, user_id, resource_id, ComponentType.VEVENT)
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
                component_type=ComponentType.VEVENT,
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
            component_type=ComponentType.VEVENT,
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
        self,
        session: AsyncSession,
        user_id: int,
        resource_ref: int | str,
        component: str,
    ) -> CalendarTarget:
        return await resolve_calendar_target(
            session,
            user_id,
            resource_ref,
            component,
            resources=self._resources,
            collections=self._collections,
            overlay=self._overlay,
        )

    async def _overlay_update(
        self,
        session: AsyncSession,
        user_id: int,
        target: CalendarTarget,
        fields: PartialEventFields,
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
            component_type=target.component_type,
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
        """overlay-add 没有远端原文可藏，DELETE 清掉 sidecar；原文只读事件才 hide。"""
        if target.is_overlay_add:
            await lock_overlay_target(self._overlay, session, user_id, target, meta)
            await self._overlay.clear(
                session,
                user_id,
                collection_id=target.collection_id,
                uid=target.uid,
                component_type=target.component_type,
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
            component_type=target.component_type,
        )
        return overlay_result_for_target(target, row.overlay_rev)

    async def _clear_overlay(
        self,
        session: AsyncSession,
        user_id: int,
        resource_id: int | str,
        meta: WriteMeta,
        component: str,
    ) -> None:
        target = await self._target(session, user_id, resource_id, component)
        assert_overlay_allowed(self._collections, target.collection, meta)
        await lock_overlay_target(self._overlay, session, user_id, target, meta)
        await self._overlay.clear(
            session,
            user_id,
            collection_id=target.collection_id,
            uid=target.uid,
            component_type=component,
        )

    async def _writable_calendar(
        self,
        session: AsyncSession,
        user_id: int,
        collection_id: int,
        component: str,
    ) -> DavCollection:
        return await writable_calendar(
            self._collections, session, user_id, collection_id, component
        )


async def owned_calendar(
    collections: CollectionService,
    session: AsyncSession,
    user_id: int,
    collection_id: int,
    component: str,
) -> DavCollection:
    """读取用户日历并校验组件类型，不 assert_writable。"""
    collection = await collections.get_owned(session, user_id, collection_id)
    if collection.type != CollectionType.CALENDAR:
        raise InvalidPayloadError("集合不是日历", collection_id=collection_id)
    if component not in collection.supported_components:
        raise UnsupportedComponentError(
            "组件类型不受此集合支持",
            component_type=component,
            collection_type=collection.type,
        )
    return collection


async def writable_calendar(
    collections: CollectionService,
    session: AsyncSession,
    user_id: int,
    collection_id: int,
    component: str,
) -> DavCollection:
    collection = await owned_calendar(collections, session, user_id, collection_id, component)
    collections.assert_writable(collection)
    return collection


def assert_overlay_allowed(
    collections: CollectionService, collection: DavCollection, meta: WriteMeta
) -> None:
    """REST 与覆盖后 MCP 默认可写 sidecar；原文 MCP 令牌把只读集合当真正只读。"""
    if meta.overlay_writes:
        return
    collections.assert_writable(collection)


def overlay_put_result(
    *,
    uid: str,
    overlay_rev: int,
    component_type: str,
    created: bool,
    resource_id: int = 0,
    href: str | None = None,
    original_etag: str | None = None,
) -> PutResult:
    return PutResult(
        resource_id=resource_id,
        href=href or f"uid:{uid}",
        etag=view_etag(original_etag, overlay_rev),
        sync_seq=None,
        created=created,
        idempotent=False,
        uid=uid,
        component_type=component_type,
    )


def overlay_result_for_target(target: CalendarTarget, overlay_rev: int) -> PutResult:
    resource = target.resource
    original = None if resource is None else resource.etag
    return overlay_put_result(
        uid=target.uid,
        overlay_rev=overlay_rev,
        component_type=target.component_type,
        created=False,
        resource_id=0 if resource is None else resource.id,
        href=f"uid:{target.uid}" if resource is None else resource.href,
        original_etag=original,
    )


async def lock_overlay_target(
    overlay: OverlayService,
    session: AsyncSession,
    user_id: int,
    target: CalendarTarget,
    meta: WriteMeta,
) -> None:
    """在集合写锁内校验覆盖 ETag 和新增项的存活状态。"""
    await overlay.lock_collection(session, user_id, target.collection_id)
    view = await overlay.view_for_uid(session, user_id, target.collection_id, target.uid)
    original = None
    if target.resource is not None:
        resource = await ResourceRepository().get_for_update(session, target.resource.id)
        if (
            resource is None
            or resource.deleted_at is not None
            or resource.collection_id != target.collection_id
            or resource.uid != target.uid
            or resource.component_type != target.component_type
        ):
            raise NotFoundError("资源不存在", uid=target.uid)
        original = resource.etag
    assert_overlay_if_match(view_etag(original, view.revision), meta.if_match)
    if target.is_overlay_add and not any(row.id == target.overlay_id for row in view.rows):
        raise NotFoundError("资源不存在", uid=target.uid)


def assert_overlay_if_match(current_etag: str, if_match: str | None) -> None:
    match_tags = parse_etag_list(if_match)
    if match_tags is None:
        return
    if match_tags != ["*"] and current_etag not in match_tags:
        raise PreconditionFailedError("etag 不匹配", expected=current_etag)


def range_start_from_recurrence_id(
    recurrence_id: str | None, *, canonical: bool = False
) -> datetime:
    if not recurrence_id:
        raise InvalidPayloadError("重复编辑需要 recurrence_id")
    # 新恢复接口接受实例列表返回的完整标识，避免日期别名命中其他窗口。
    if canonical and re.fullmatch(r"[0-9]{8}(?:T[0-9]{6}Z?)?", recurrence_id) is None:
        raise InvalidPayloadError("非法 recurrence_id", recurrence_id=recurrence_id)
    text = recurrence_id.strip()
    try:
        if len(text) == 8 and text.isdigit():
            return datetime.strptime(text, "%Y%m%d").replace(tzinfo=UTC)
        if len(text) == 16 and text.endswith("Z") and text[:8].isdigit():
            return datetime.strptime(text, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
        if len(text) == 15 and "T" in text and text[:8].isdigit():
            return datetime.strptime(text, "%Y%m%dT%H%M%S").replace(tzinfo=UTC)
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise InvalidPayloadError("非法 recurrence_id", recurrence_id=recurrence_id) from exc
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed


def _validate_scope(scope: RecurrenceScope, recurrence_id: str | None) -> None:
    if scope not in {"this", "this_and_future", "all"}:
        raise InvalidPayloadError("非法编辑范围", scope=scope)
    if scope in {"this", "this_and_future"} and not recurrence_id:
        raise InvalidPayloadError("重复编辑需要 recurrence_id", scope=scope)


def _replace_uids(component: CalComponent, uid: str) -> None:
    if component.get("UID") is not None:
        component.replace("UID", uid)
    for child in component.components:
        _replace_uids(child, uid)
