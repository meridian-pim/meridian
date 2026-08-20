"""VEVENT 结构化写入。

事务边界：调用方持有 session。写方法只 flush，不 commit。
副作用经 ResourceService.put / delete：dav_resources、投影、历史与 collection_changes。
"""

from __future__ import annotations

from dataclasses import replace

from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import Clock, get_clock
from meridian.core.errors import InvalidPayloadError, UnsupportedComponentError
from meridian.core.ids import new_rest_href, new_uid
from meridian.db.models.collection import DavCollection
from meridian.db.models.resource import DavResource
from meridian.db.types import CollectionType, ComponentType
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import CollectionService
from meridian.domain.events.schemas import (
    EventFields,
    PartialEventFields,
    RecurrenceScope,
    SplitResult,
)
from meridian.domain.events.service import user_tzid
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

    async def create(
        self,
        session: AsyncSession,
        user_id: int,
        collection_id: int,
        fields: EventFields,
        meta: WriteMeta,
    ) -> PutResult:
        """从结构化字段创建 VEVENT。

        事务边界：调用方持有 session；只 flush，不 commit。
        副作用：ResourceService.put（投影、历史、sync_seq）。
        """
        collection = await self._writable_calendar(
            session, user_id, collection_id, ComponentType.VEVENT
        )
        uid = new_uid()
        href = new_rest_href()
        raw = from_event_fields(fields, uid=uid, dtstamp=self._clock.now())
        return await self._resources.put(
            session,
            collection_id=collection.id,
            href=href,
            raw_data=raw,
            meta=meta,
        )

    async def update(
        self,
        session: AsyncSession,
        user_id: int,
        resource_id: int,
        fields: PartialEventFields,
        meta: WriteMeta,
        scope: RecurrenceScope = "all",
        recurrence_id: str | None = None,
    ) -> PutResult | SplitResult:
        """PATCH 已有 VEVENT；scope=this_and_future 时拆成两条资源。

        事务边界：调用方持有 session；只 flush，不 commit。
        副作用：一次或两次 ResourceService.put。
        """
        resource, collection, tzid = await self._owned_event(session, user_id, resource_id)
        _validate_scope(scope, recurrence_id)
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
        resource_id: int,
        meta: WriteMeta,
        scope: RecurrenceScope = "all",
        recurrence_id: str | None = None,
    ) -> PutResult | int:
        """删除整条资源，或按范围排除 / 截断重复实例。

        事务边界：调用方持有 session；只 flush，不 commit。
        副作用：ResourceService.delete 或 put。
        """
        resource, collection, tzid = await self._owned_event(session, user_id, resource_id)
        _validate_scope(scope, recurrence_id)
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
        resource_id: int,
        dest_collection_id: int,
        meta: WriteMeta,
    ) -> PutResult:
        """把 VEVENT 移到另一本可写日历。UID 与 href 不变。

        事务边界：调用方持有 session；只 flush，不 commit。
        副作用：ResourceService.move（两边 collection_changes、投影 collection_id、history）。
        """
        await self._owned_event(session, user_id, resource_id)
        dest = await self._writable_calendar(
            session, user_id, dest_collection_id, ComponentType.VEVENT
        )
        return await self._resources.move(
            session,
            resource_id=resource_id,
            dest_collection_id=dest.id,
            meta=meta,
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

    async def _owned_event(
        self, session: AsyncSession, user_id: int, resource_id: int
    ) -> tuple[DavResource, DavCollection, str]:
        resource = await self._resources.get_owned(session, user_id, resource_id)
        collection = await self._writable_calendar(
            session, user_id, resource.collection_id, ComponentType.VEVENT
        )
        if resource.component_type != ComponentType.VEVENT:
            raise InvalidPayloadError("不是 VEVENT", resource_id=resource_id)
        tzid = await user_tzid(session, user_id, self._runtime.users.default_tzid)
        return resource, collection, tzid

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


async def writable_calendar(
    collections: CollectionService,
    session: AsyncSession,
    user_id: int,
    collection_id: int,
    component: str,
) -> DavCollection:
    collection = await collections.get_owned(session, user_id, collection_id)
    collections.assert_writable(collection)
    if collection.type != CollectionType.CALENDAR:
        raise InvalidPayloadError("集合不是日历", collection_id=collection_id)
    if component not in collection.supported_components:
        raise UnsupportedComponentError(
            "组件类型不受此集合支持",
            component_type=component,
            collection_type=collection.type,
        )
    return collection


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
