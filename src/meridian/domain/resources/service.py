"""统一写入管线。

所有写操作必须经过本服务。单个事务内完成 11 步（见 docs/01-architecture.md 第 2 节）。
本服务不 commit，只 flush；步骤 11 将副作用 hook 入队，事务提交后由
session_scope 或 run_after_commit_hooks 执行。
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import Clock, get_clock
from meridian.core.errors import (
    ConflictError,
    InvalidPayloadError,
    NotFoundError,
    PreconditionFailedError,
    ResourceTooLargeError,
    UnsupportedComponentError,
)
from meridian.core.hashing import content_hash, etag_for, parse_etag_list
from meridian.core.ids import is_valid_href
from meridian.db.models.collection import DavCollection
from meridian.db.models.resource import DavResource
from meridian.db.models.user import User
from meridian.db.session import AFTER_COMMIT_KEY
from meridian.db.types import CollectionType, ComponentType, JournalChangeType, VersionChangeType
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import CollectionService
from meridian.domain.contacts.service import ContactService
from meridian.domain.events.service import EventService
from meridian.domain.history.service import HistoryService
from meridian.domain.resources.repository import ResourceRepository
from meridian.domain.resources.schemas import PutResult, WriteMeta
from meridian.domain.sync_journal.service import SyncJournalService
from meridian.domain.tags.service import TagService
from meridian.formats.fold import as_bytes, canonical_bytes
from meridian.formats.ical.merge import merge as merge_ical
from meridian.formats.ical.parse import ParsedCalendarObject
from meridian.formats.ical.parse import parse as parse_ical
from meridian.formats.vcard.merge import merge as merge_vcard
from meridian.formats.vcard.parse import ParsedContact
from meridian.formats.vcard.parse import parse as parse_vcard

AfterCommitHook = Callable[[], Awaitable[None]]


def queue_after_commit(session: AsyncSession, hook: AfterCommitHook) -> None:
    """Queue a hook to run after the outermost transaction commits."""
    queued: list[AfterCommitHook] = session.info.setdefault(AFTER_COMMIT_KEY, [])
    queued.append(hook)


async def run_after_commit_hooks(session: AsyncSession) -> None:
    """Drain and await queued hooks. Safe to call when empty.

    The queue is popped before any hook runs, so a retry cannot double-fire and a
    hook that queues more work is deferred to a future commit. Fail-fast: the
    first exception aborts remaining hooks.
    """
    queued = session.info.pop(AFTER_COMMIT_KEY, []) or []
    hooks: list[AfterCommitHook] = list(queued)
    for hook in hooks:
        await hook()


@dataclass
class _ParsedWrite:
    uid: str
    component_type: str
    categories: list[str]
    stored: str
    digest: str
    etag: str
    ical: ParsedCalendarObject | None
    vcard: ParsedContact | None


class ResourceService:
    def __init__(self, runtime: RuntimeSettings, clock: Clock | None = None) -> None:
        self._runtime = runtime
        self._clock = clock or get_clock()
        self._repo = ResourceRepository()
        self.collections = CollectionService()
        self.events = EventService(runtime, self._clock)
        self.contacts = ContactService()
        self.tags = TagService()
        self.history = HistoryService()
        self.sync = SyncJournalService(self._clock)
        self._after_commit: list[AfterCommitHook] = []

    def register_after_commit(self, hook: AfterCommitHook) -> None:
        self._after_commit.append(hook)

    def _queue_registered_hooks(self, session: AsyncSession) -> None:
        for hook in self._after_commit:
            queue_after_commit(session, hook)

    async def put(
        self,
        session: AsyncSession,
        *,
        collection_id: int,
        href: str,
        raw_data: str | bytes,
        content_type: str | None = None,
        meta: WriteMeta | None = None,
    ) -> PutResult:
        meta = meta or WriteMeta()
        if not is_valid_href(href):
            raise InvalidPayloadError("非法 href", href=href)

        collection = await self.collections.get_for_update(session, collection_id)
        self.collections.assert_writable(collection)
        user = await session.get(User, collection.user_id)
        default_tzid = user.default_tzid if user else self._runtime.users.default_tzid

        payload = as_bytes(raw_data)
        if len(payload) > self._runtime.dav.max_resource_size:
            raise ResourceTooLargeError(
                "资源超过大小上限",
                size=len(payload),
                limit=self._runtime.dav.max_resource_size,
            )

        existing = await self._repo.get_by_href_for_update(session, collection_id, href)
        live = existing is not None and existing.deleted_at is None
        _check_put_preconditions(
            live=live,
            current_etag=existing.etag if live and existing is not None else None,
            if_match=meta.if_match,
            if_none_match=meta.if_none_match,
        )

        if meta.compat_merge and existing is not None and existing.deleted_at is None:
            payload = _compat_merge(collection, existing.raw_data.encode("utf-8"), payload)

        parsed = _parse_write(collection, payload, default_tzid)
        if parsed.component_type not in collection.supported_components:
            raise UnsupportedComponentError(
                "组件类型不受此集合支持",
                component_type=parsed.component_type,
                collection_type=collection.type,
            )

        if live and existing is not None and existing.content_hash == parsed.digest:
            return PutResult(
                resource_id=existing.id,
                href=existing.href,
                etag=existing.etag,
                sync_seq=None,
                created=False,
                idempotent=True,
                uid=existing.uid,
                component_type=existing.component_type,
            )

        if parsed.uid:
            twin = await self._repo.get_live_by_uid(session, collection_id, parsed.uid)
            if twin is not None and (existing is None or twin.id != existing.id):
                raise ConflictError("集合内 UID 已存在", uid=parsed.uid)

        now = self._clock.now()
        created = existing is None or existing.deleted_at is not None
        if existing is None:
            resource = DavResource(
                collection_id=collection_id,
                href=href,
                uid=parsed.uid,
                component_type=parsed.component_type,
                raw_data=parsed.stored,
                content_type=content_type or _content_type(collection),
                etag=parsed.etag,
                content_hash=parsed.digest,
                size_bytes=len(parsed.stored.encode("utf-8")),
                source_type=collection.source_type,
            )
            await self._repo.add(session, resource)
        else:
            resource = existing
            resource.uid = parsed.uid
            resource.component_type = parsed.component_type
            resource.raw_data = parsed.stored
            resource.content_type = content_type or _content_type(collection)
            resource.etag = parsed.etag
            resource.content_hash = parsed.digest
            resource.size_bytes = len(parsed.stored.encode("utf-8"))
            resource.deleted_at = None
            resource.updated_at = now
            await session.flush()

        await self._rebuild(session, collection, resource, parsed, default_tzid)
        change_type = VersionChangeType.CREATE if created else VersionChangeType.UPDATE
        await self.history.append(
            session,
            resource_id=resource.id,
            raw_data=resource.raw_data,
            etag=resource.etag,
            content_hash=resource.content_hash,
            change_type=change_type,
            actor_type=meta.actor_type,
            actor_id=meta.actor_id,
            source=meta.source,
            client_info=meta.client_info,
        )
        journal_type = JournalChangeType.CREATE if created else JournalChangeType.UPDATE
        seq = await self.sync.append(
            session,
            collection_id=collection.id,
            resource_id=resource.id,
            href=resource.href,
            change_type=journal_type,
            etag=resource.etag,
        )
        self._queue_registered_hooks(session)
        return PutResult(
            resource_id=resource.id,
            href=resource.href,
            etag=resource.etag,
            sync_seq=seq,
            created=created,
            idempotent=False,
            uid=resource.uid,
            component_type=resource.component_type,
        )

    async def delete(
        self,
        session: AsyncSession,
        *,
        resource_id: int,
        meta: WriteMeta | None = None,
    ) -> int:
        meta = meta or WriteMeta()
        resource = await self._repo.get_for_update(session, resource_id)
        if resource is None or resource.deleted_at is not None:
            raise NotFoundError("资源不存在", resource_id=resource_id)
        collection = await self.collections.get_for_update(session, resource.collection_id)
        self.collections.assert_writable(collection)
        _check_match(resource.etag, meta.if_match)

        now = self._clock.now()
        resource.deleted_at = now
        resource.updated_at = now
        await self._clear_projections(session, collection, resource)
        await self.history.append(
            session,
            resource_id=resource.id,
            raw_data=None,
            etag=resource.etag,
            content_hash=resource.content_hash,
            change_type=VersionChangeType.DELETE,
            actor_type=meta.actor_type,
            actor_id=meta.actor_id,
            source=meta.source,
            client_info=meta.client_info,
        )
        seq = await self.sync.append(
            session,
            collection_id=collection.id,
            resource_id=resource.id,
            href=resource.href,
            change_type=JournalChangeType.DELETE,
            etag=resource.etag,
        )
        self._queue_registered_hooks(session)
        return seq

    async def restore(
        self,
        session: AsyncSession,
        *,
        resource_id: int,
        version_no: int | None = None,
        meta: WriteMeta | None = None,
    ) -> PutResult:
        meta = meta or WriteMeta()
        resource = await self._repo.get_for_update(session, resource_id)
        if resource is None:
            raise NotFoundError("资源不存在", resource_id=resource_id)
        collection = await self.collections.get_for_update(session, resource.collection_id)
        self.collections.assert_writable(collection)
        user = await session.get(User, collection.user_id)
        default_tzid = user.default_tzid if user else self._runtime.users.default_tzid

        if version_no is None:
            source_version = await self.history.last_content(session, resource.id)
        else:
            source_version = await self.history.get_version(session, resource.id, version_no)
        raw_data = source_version.raw_data
        if raw_data is None:
            raise InvalidPayloadError("该版本没有可恢复的内容", version_no=version_no)

        parsed = _parse_write(collection, raw_data.encode("utf-8"), default_tzid)
        now = self._clock.now()
        resource.raw_data = parsed.stored
        resource.etag = parsed.etag
        resource.content_hash = parsed.digest
        resource.uid = parsed.uid
        resource.component_type = parsed.component_type
        resource.size_bytes = len(parsed.stored.encode("utf-8"))
        resource.deleted_at = None
        resource.updated_at = now
        await session.flush()

        await self._rebuild(session, collection, resource, parsed, default_tzid)
        await self.history.append(
            session,
            resource_id=resource.id,
            raw_data=resource.raw_data,
            etag=resource.etag,
            content_hash=resource.content_hash,
            change_type=VersionChangeType.RESTORE,
            actor_type=meta.actor_type,
            actor_id=meta.actor_id,
            source=meta.source,
            client_info=meta.client_info,
            restored_from=source_version.version_no,
        )
        seq = await self.sync.append(
            session,
            collection_id=collection.id,
            resource_id=resource.id,
            href=resource.href,
            change_type=JournalChangeType.CREATE,
            etag=resource.etag,
        )
        self._queue_registered_hooks(session)
        return PutResult(
            resource_id=resource.id,
            href=resource.href,
            etag=resource.etag,
            sync_seq=seq,
            created=True,
            idempotent=False,
            uid=resource.uid,
            component_type=resource.component_type,
        )

    async def reindex_one(self, session: AsyncSession, resource: DavResource) -> None:
        """从 raw_data 重建单条资源的投影。调用方持有 session；只 flush，不 commit。"""
        collection = await self.collections.get(session, resource.collection_id)
        user = await session.get(User, collection.user_id)
        default_tzid = user.default_tzid if user else self._runtime.users.default_tzid
        parsed = _parse_write(collection, resource.raw_data.encode("utf-8"), default_tzid)
        await self._rebuild(session, collection, resource, parsed, default_tzid)

    async def reindex(self, session: AsyncSession, *, collection_id: int | None = None) -> int:
        """从 raw_data 重建存活资源的投影。可选限定集合。调用方持有 session；只 flush。"""
        resources = await self._repo.list_live(session, collection_id)
        count = 0
        for resource in resources:
            await self.reindex_one(session, resource)
            count += 1
        return count

    async def _rebuild(
        self,
        session: AsyncSession,
        collection: DavCollection,
        resource: DavResource,
        parsed: _ParsedWrite,
        default_tzid: str,
    ) -> None:
        if collection.type == CollectionType.CALENDAR:
            if parsed.ical is None:
                raise InvalidPayloadError("日历资源解析结果缺失")
            await self.contacts.clear_projection(session, resource.id)
            await self.events.rebuild_projection(
                session, resource, parsed.ical, default_tzid=default_tzid
            )
        else:
            if parsed.vcard is None:
                raise InvalidPayloadError("联系人资源解析结果缺失")
            await self.events.clear_projection(session, resource.id)
            await self.contacts.rebuild_projection(session, resource, parsed.vcard)
        await self.tags.sync_categories(
            session,
            user_id=collection.user_id,
            resource_id=resource.id,
            categories=parsed.categories,
        )

    async def _clear_projections(
        self, session: AsyncSession, collection: DavCollection, resource: DavResource
    ) -> None:
        await self.events.clear_projection(session, resource.id)
        await self.contacts.clear_projection(session, resource.id)
        await self.tags.sync_categories(
            session, user_id=collection.user_id, resource_id=resource.id, categories=[]
        )


def _content_type(collection: DavCollection) -> str:
    if collection.type == CollectionType.CALENDAR:
        return "text/calendar"
    return "text/vcard"


def _compat_merge(collection: DavCollection, old: bytes, new: bytes) -> bytes:
    if collection.type == CollectionType.CALENDAR:
        return merge_ical(old, new)
    return merge_vcard(old, new)


def _parse_write(collection: DavCollection, payload: bytes, default_tzid: str) -> _ParsedWrite:
    stored = canonical_bytes(payload).decode("utf-8")
    digest = content_hash(canonical_bytes(payload))
    etag = etag_for(digest)
    if collection.type == CollectionType.CALENDAR:
        parsed = parse_ical(payload, default_tzid=default_tzid)
        return _ParsedWrite(
            uid=parsed.uid,
            component_type=parsed.component_type,
            categories=parsed.categories,
            stored=stored,
            digest=digest,
            etag=etag,
            ical=parsed,
            vcard=None,
        )
    parsed_c = parse_vcard(payload)
    return _ParsedWrite(
        uid=parsed_c.uid,
        component_type=ComponentType.VCARD,
        categories=parsed_c.categories,
        stored=stored,
        digest=digest,
        etag=etag,
        ical=None,
        vcard=parsed_c,
    )


def _check_put_preconditions(
    *,
    live: bool,
    current_etag: str | None,
    if_match: str | None,
    if_none_match: str | None,
) -> None:
    none_tags = parse_etag_list(if_none_match)
    match_tags = parse_etag_list(if_match)
    if none_tags == ["*"] and live:
        raise PreconditionFailedError("If-None-Match:* 但资源已存在")
    if match_tags is not None:
        if not live:
            raise PreconditionFailedError("If-Match 指向不存在的资源")
        if match_tags != ["*"] and (current_etag is None or current_etag not in match_tags):
            raise PreconditionFailedError("etag 不匹配", expected=current_etag)


def _check_match(current_etag: str, if_match: str | None) -> None:
    match_tags = parse_etag_list(if_match)
    if match_tags is None:
        return
    if match_tags != ["*"] and current_etag not in match_tags:
        raise PreconditionFailedError("etag 不匹配", expected=current_etag)
