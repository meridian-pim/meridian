"""统一写入管线。

所有写操作必须经过本服务。单个事务内完成 11 步（见 docs/01-architecture.md 第 2 节）。
本服务不 commit，只 flush；步骤 11 将副作用 hook 入队，事务提交后由
session_scope 或 run_after_commit_hooks 执行。
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from sqlalchemy import delete, select
from sqlalchemy import update as sql_update
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import Clock, get_clock
from meridian.core.errors import (
    ConflictError,
    InvalidPayloadError,
    NotFoundError,
    PermissionDeniedError,
    PreconditionFailedError,
    ReadOnlyCollectionError,
    ResourceTooLargeError,
    UnsupportedComponentError,
)
from meridian.core.hashing import content_hash, etag_for, parse_etag_list
from meridian.core.ids import is_valid_href
from meridian.core.live import Kind, publish
from meridian.db.models.calendar_index import CalendarIndex, CalendarOccurrence
from meridian.db.models.collection import DavCollection
from meridian.db.models.contact_index import ContactIndex
from meridian.db.models.resource import DavResource
from meridian.db.models.task_organization import TaskLink
from meridian.db.models.user import User
from meridian.db.session import AFTER_COMMIT_KEY
from meridian.db.types import (
    ActorType,
    ChangeSource,
    CollectionType,
    ComponentType,
    JournalChangeType,
    SourceType,
    VersionChangeType,
)
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import CollectionService
from meridian.domain.contacts.service import ContactService
from meridian.domain.events.service import EventService
from meridian.domain.history.service import HistoryService
from meridian.domain.resources.repository import ResourceRepository
from meridian.domain.resources.schemas import PutResult, SnapshotResource, WriteMeta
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

_LIVE_KIND: dict[str, Kind] = {
    ComponentType.VEVENT: "events",
    ComponentType.VTODO: "tasks",
    ComponentType.VCARD: "contacts",
}


def queue_after_commit(session: AsyncSession, hook: AfterCommitHook) -> None:
    """Queue a hook to run after the outermost transaction commits."""
    queued: list[AfterCommitHook] = session.info.setdefault(AFTER_COMMIT_KEY, [])
    queued.append(hook)


def queue_live_notify(session: AsyncSession, user_id: int, *kinds: Kind) -> None:
    if not kinds:
        return

    async def _hook() -> None:
        publish(user_id, kinds)

    queue_after_commit(session, _hook)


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


@dataclass(frozen=True, slots=True)
class _CollectionSnap:
    id: int
    user_id: int
    type: str
    source_type: str
    supported_components: tuple[str, ...]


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
        self._collection_snaps: dict[int, _CollectionSnap] = {}
        self._user_cache: dict[int, User | None] = {}

    def register_after_commit(self, hook: AfterCommitHook) -> None:
        self._after_commit.append(hook)

    def _queue_registered_hooks(
        self, session: AsyncSession, *, user_id: int, component_type: str
    ) -> None:
        for hook in self._after_commit:
            queue_after_commit(session, hook)
        kind = _LIVE_KIND.get(component_type)
        if kind is not None:
            queue_live_notify(session, user_id, kind)

    def _is_system_generated(self, collection: _CollectionSnap, meta: WriteMeta) -> bool:
        return (
            collection.source_type == SourceType.GENERATED
            and meta.actor_type == ActorType.SYSTEM
            and meta.source == ChangeSource.JOB
        )

    def _is_external_sync(self, collection: _CollectionSnap, meta: WriteMeta) -> bool:
        return (
            collection.source_type == SourceType.EXTERNAL
            and meta.actor_type == ActorType.EXTERNAL
            and meta.source == ChangeSource.SYNC
        )

    def _assert_write_allowed(
        self,
        collection: _CollectionSnap,
        meta: WriteMeta,
        *,
        allow_feed_sync: bool = False,
    ) -> None:
        if (
            self._is_system_generated(collection, meta)
            or self._is_external_sync(collection, meta)
            or (
                allow_feed_sync
                and collection.source_type == SourceType.LOCAL
                and meta.actor_type == ActorType.EXTERNAL
                and meta.source == ChangeSource.SYNC
            )
        ):
            return
        if collection.source_type != SourceType.LOCAL:
            raise ReadOnlyCollectionError(
                "只读集合不允许写入",
                collection_id=collection.id,
                source_type=collection.source_type,
            )

    async def _snap_collection(self, session: AsyncSession, collection_id: int) -> _CollectionSnap:
        cached = self._collection_snaps.get(collection_id)
        if cached is not None:
            return cached
        collection = await self.collections.get_for_update(session, collection_id)
        snap = _CollectionSnap(
            id=collection.id,
            user_id=collection.user_id,
            type=collection.type,
            source_type=collection.source_type,
            supported_components=tuple(collection.supported_components),
        )
        self._collection_snaps[collection_id] = snap
        return snap

    async def _default_tzid(self, session: AsyncSession, user_id: int) -> str:
        if user_id not in self._user_cache:
            self._user_cache[user_id] = await session.get(User, user_id)
        user = self._user_cache[user_id]
        return user.default_tzid if user else self._runtime.users.default_tzid

    async def get(
        self,
        session: AsyncSession,
        resource_id: int,
        *,
        include_deleted: bool = True,
    ) -> DavResource:
        """按 id 读取资源，不校验所有者。集合已删仍返回。默认含墓碑。只查询。"""
        resource = await self._repo.get(session, resource_id)
        if resource is None:
            raise NotFoundError("资源不存在", resource_id=resource_id)
        if not include_deleted and resource.deleted_at is not None:
            raise NotFoundError("资源不存在", resource_id=resource_id)
        return resource

    async def get_owned(
        self,
        session: AsyncSession,
        user_id: int,
        resource_id: int,
        *,
        include_deleted: bool = False,
    ) -> DavResource:
        """按 id 读取当前用户拥有的资源。跨用户时返回 not_found，避免泄露存在性。

        事务边界：调用方持有 session；只查询，不 flush。
        """
        resource = await self._repo.get(session, resource_id)
        if resource is None:
            raise NotFoundError("资源不存在", resource_id=resource_id)
        if not include_deleted and resource.deleted_at is not None:
            raise NotFoundError("资源不存在", resource_id=resource_id)
        collection = await self.collections.get(session, resource.collection_id)
        if collection.user_id != user_id:
            raise NotFoundError("资源不存在", resource_id=resource_id)
        return resource

    async def get_owned_by_uid(
        self,
        session: AsyncSession,
        user_id: int,
        uid: str,
        *,
        include_deleted: bool = False,
        component_type: str | None = None,
        visible: Callable[[DavResource], bool] | None = None,
    ) -> DavResource:
        """按 UID 读取当前用户拥有的资源。多集合命中同一 UID 时 ConflictError。

        可在冲突检查前限定组件类型和可见范围。只查询，不 flush。
        """
        matches = await self._repo.get_live_by_uid_for_user(
            session, user_id, uid, include_deleted=include_deleted, component_type=component_type
        )
        if visible is not None:
            matches = [row for row in matches if visible(row)]
        if not matches:
            raise NotFoundError("资源不存在", uid=uid)
        if len(matches) > 1:
            raise ConflictError(
                "多个集合含有相同 UID，请改用数字 id",
                uid=uid,
                resource_ids=[row.id for row in matches],
            )
        return matches[0]

    async def list_live_in_collection_for_snapshot(
        self, session: AsyncSession, user_id: int, collection_id: int
    ) -> list[SnapshotResource]:
        """按归属锁定集合和存活资源直至事务结束，供插件在同一事务对账。"""
        owned = await session.scalar(
            select(DavCollection.id)
            .where(
                DavCollection.id == collection_id,
                DavCollection.user_id == user_id,
                DavCollection.deleted_at.is_(None),
            )
            .with_for_update()
        )
        if owned is None:
            raise NotFoundError("集合不存在", collection_id=collection_id)
        # 删除路径可能先锁资源再锁集合，遇到并发写直接中止本轮而不反向等待。
        rows = await session.execute(
            select(DavResource.id, DavResource.uid, DavResource.generation, DavResource.etag)
            .where(DavResource.collection_id == owned, DavResource.deleted_at.is_(None))
            .with_for_update(nowait=True)
        )
        return [
            SnapshotResource(id=rid, uid=uid, revision=f"{generation}:{etag}")
            for rid, uid, generation, etag in rows
        ]

    async def list_live_in_collection(
        self,
        session: AsyncSession,
        user_id: int,
        collection_id: int,
    ) -> list[DavResource]:
        """列出某用户某集合的存活资源（不含软删）。

        事务边界：调用方持有 session；先校验集合所有权，再查询，不 flush。
        副作用：无。
        """
        collection = await self.collections.get_owned(session, user_id, collection_id)
        return await self._repo.list_live(session, collection.id)

    async def put(
        self,
        session: AsyncSession,
        *,
        collection_id: int,
        href: str,
        raw_data: str | bytes,
        content_type: str | None = None,
        generated_from_id: int | None = None,
        generated_kind: str | None = None,
        external_source_id: int | None = None,
        external_href: str | None = None,
        external_etag: str | None = None,
        meta: WriteMeta | None = None,
        loaded: DavResource | None = None,
        skip_lookup: bool = False,
    ) -> PutResult:
        """写入或覆盖集合内的一个资源。

        事务边界：调用方持有 session；只 flush，不 commit。
        副作用：插入或更新 dav_resources（含 generated_* / external_*），重建投影，
        通常追加 resource_versions 与 collection_changes（generated 集合上的系统
        通道跳过 resource_versions；external 同步通道不跳过）。事务提交后执行
        after-commit hooks。

        同步引擎须使用
        ``WriteMeta(actor_type=ActorType.EXTERNAL, actor_id=source_id, source=ChangeSource.SYNC)``，
        才能写入 ``source_type='external'`` 集合并持久化 ``external_source_id`` /
        ``external_href`` / ``external_etag``。幂等短路同时比较这三列，仅远端
        ETag 变化时仍会落库。

        ``skip_lookup=True`` 时使用 ``loaded``（可为 ``None`` 表示确定不存在），
        跳过按 href 的 SELECT FOR UPDATE，供同一事务内已加载目标集的系统对账。
        """
        meta = meta or WriteMeta()
        if not is_valid_href(href):
            raise InvalidPayloadError("非法 href", href=href)

        collection = await self._snap_collection(session, collection_id)
        self._assert_write_allowed(collection, meta, allow_feed_sync=True)
        default_tzid = await self._default_tzid(session, collection.user_id)

        payload = as_bytes(raw_data)
        if len(payload) > self._runtime.dav.max_resource_size:
            raise ResourceTooLargeError(
                "资源超过大小上限",
                size=len(payload),
                limit=self._runtime.dav.max_resource_size,
            )

        if skip_lookup:
            existing = loaded
        elif self._is_system_generated(collection, meta):
            existing = await self._repo.get_by_href(session, collection_id, href)
        else:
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

        feed_sync = (
            collection.source_type == SourceType.LOCAL
            and meta.actor_type == ActorType.EXTERNAL
            and meta.source == ChangeSource.SYNC
        )
        if feed_sync:
            if (
                external_source_id is None
                or external_source_id != meta.actor_id
                or not external_href
                or external_etag is None
            ):
                raise InvalidPayloadError("ICS 同步缺少有效的来源标识")
        elif (
            existing is not None
            and existing.external_source_id is not None
            and collection.source_type == SourceType.LOCAL
        ):
            external_source_id = existing.external_source_id
            external_href = existing.external_href
            external_etag = (
                existing.external_etag if existing.content_hash == parsed.digest else None
            )

        if (
            live
            and existing is not None
            and existing.content_hash == parsed.digest
            and existing.generated_from_id == generated_from_id
            and existing.generated_kind == generated_kind
            and existing.external_source_id == external_source_id
            and existing.external_href == external_href
            and existing.external_etag == external_etag
        ):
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

        if (
            parsed.uid
            and not (live and existing is not None and existing.uid == parsed.uid)
            and not (existing is None and self._is_system_generated(collection, meta))
        ):
            twin = await self._repo.get_live_by_uid(session, collection_id, parsed.uid)
            if twin is not None and (existing is None or twin.id != existing.id):
                raise ConflictError("集合内 UID 已存在", uid=parsed.uid)

        now = self._clock.now()
        created = existing is None or existing.deleted_at is not None
        brand_new = existing is None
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
                generated_from_id=generated_from_id,
                generated_kind=generated_kind,
                external_source_id=external_source_id,
                external_href=external_href,
                external_etag=external_etag,
            )
            await self._repo.add(session, resource)
        else:
            resource = existing
            if resource.component_type in (ComponentType.VTODO, ComponentType.VEVENT) and (
                created
                or resource.uid != parsed.uid
                or parsed.component_type != resource.component_type
            ):
                # 同 href 的新资源复用行号，不应认领旧资源的项目或子项。回收站恢复走 restore。
                await session.execute(delete(TaskLink).where(TaskLink.resource_id == resource.id))
                await session.execute(
                    sql_update(TaskLink)
                    .where(TaskLink.parent_id == resource.id)
                    .values(parent_id=None)
                )
            resource.uid = parsed.uid
            resource.component_type = parsed.component_type
            resource.raw_data = parsed.stored
            resource.content_type = content_type or _content_type(collection)
            resource.etag = parsed.etag
            resource.content_hash = parsed.digest
            resource.size_bytes = len(parsed.stored.encode("utf-8"))
            resource.deleted_at = None
            resource.updated_at = now
            resource.generated_from_id = generated_from_id
            resource.generated_kind = generated_kind
            resource.external_source_id = external_source_id
            resource.external_href = external_href
            resource.external_etag = external_etag
            await session.flush()

        await self._rebuild(
            session,
            collection,
            resource,
            parsed,
            default_tzid,
            clear=not brand_new,
        )
        if not self._is_system_generated(collection, meta):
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
        await self._maybe_enqueue_highlights(session, collection, resource.id, meta)
        self._queue_registered_hooks(
            session, user_id=collection.user_id, component_type=resource.component_type
        )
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

    async def move(
        self,
        session: AsyncSession,
        *,
        resource_id: int,
        dest_collection_id: int,
        meta: WriteMeta | None = None,
    ) -> PutResult:
        """把资源移到另一集合。UID、href、ETag 与 raw_data 不变。

        事务边界：调用方持有 session；只 flush，不 commit。
        副作用：更新 dav_resources.collection_id 与投影 collection_id；
        源集合 collection_changes=delete、目标集合 =create；追加 history UPDATE。
        同集合为幂等短路，不写 journal / history。
        """
        meta = meta or WriteMeta()
        resource = await self._repo.get_for_update(session, resource_id)
        if resource is None or resource.deleted_at is not None:
            raise NotFoundError("资源不存在", resource_id=resource_id)
        _check_match(resource.etag, meta.if_match)
        source_id = resource.collection_id
        if dest_collection_id == source_id:
            return PutResult(
                resource_id=resource.id,
                href=resource.href,
                etag=resource.etag,
                sync_seq=None,
                created=False,
                idempotent=True,
                uid=resource.uid,
                component_type=resource.component_type,
            )
        for collection_id in sorted({source_id, dest_collection_id}):
            await self._snap_collection(session, collection_id)
        source = self._collection_snaps[source_id]
        dest = self._collection_snaps[dest_collection_id]
        if dest.user_id != source.user_id:
            raise NotFoundError("集合不存在", collection_id=dest_collection_id)
        self._assert_write_allowed(source, meta)
        self._assert_write_allowed(dest, meta)
        if dest.type != source.type:
            raise InvalidPayloadError("不能移动到不同类型的集合", collection_id=dest.id)
        if resource.component_type not in dest.supported_components:
            raise UnsupportedComponentError(
                "组件类型不受此集合支持",
                component_type=resource.component_type,
                collection_type=dest.type,
            )
        href_clash = await self._repo.get_by_href(session, dest.id, resource.href)
        if href_clash is not None:
            raise ConflictError("目标集合已存在相同 href", href=resource.href)
        if resource.uid:
            twin = await self._repo.get_live_by_uid(session, dest.id, resource.uid)
            if twin is not None:
                raise ConflictError("集合内 UID 已存在", uid=resource.uid)

        now = self._clock.now()
        resource.collection_id = dest.id
        resource.updated_at = now
        await session.flush()
        await session.execute(
            sql_update(CalendarIndex)
            .where(CalendarIndex.resource_id == resource.id)
            .values(collection_id=dest.id)
        )
        await session.execute(
            sql_update(CalendarOccurrence)
            .where(CalendarOccurrence.resource_id == resource.id)
            .values(collection_id=dest.id)
        )
        await session.execute(
            sql_update(ContactIndex)
            .where(ContactIndex.resource_id == resource.id)
            .values(collection_id=dest.id)
        )
        if not self._is_system_generated(dest, meta):
            await self.history.append(
                session,
                resource_id=resource.id,
                raw_data=resource.raw_data,
                etag=resource.etag,
                content_hash=resource.content_hash,
                change_type=VersionChangeType.UPDATE,
                actor_type=meta.actor_type,
                actor_id=meta.actor_id,
                source=meta.source,
                client_info=meta.client_info,
            )
        await self.sync.append(
            session,
            collection_id=source.id,
            resource_id=resource.id,
            href=resource.href,
            change_type=JournalChangeType.DELETE,
            etag=resource.etag,
        )
        seq = await self.sync.append(
            session,
            collection_id=dest.id,
            resource_id=resource.id,
            href=resource.href,
            change_type=JournalChangeType.CREATE,
            etag=resource.etag,
        )
        await self._maybe_enqueue_highlights(session, dest, resource.id, meta)
        self._queue_registered_hooks(
            session, user_id=dest.user_id, component_type=resource.component_type
        )
        return PutResult(
            resource_id=resource.id,
            href=resource.href,
            etag=resource.etag,
            sync_seq=seq,
            created=False,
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
        hard: bool = False,
    ) -> int:
        """删除资源。默认软删除；``hard=True`` 仅系统通道可物理删除。

        事务边界：调用方持有 session；只 flush，不 commit。
        副作用：软删写入 deleted_at、清空投影、追加历史与 collection_changes；
        硬删清空投影、追加 collection_changes 后物理删除行（不写
        resource_versions）。事务提交后执行 after-commit hooks。
        """
        meta = meta or WriteMeta()
        resource = await self._repo.get_for_update(session, resource_id)
        if resource is None or resource.deleted_at is not None:
            raise NotFoundError("资源不存在", resource_id=resource_id)
        collection = await self._snap_collection(session, resource.collection_id)
        self._assert_write_allowed(collection, meta, allow_feed_sync=True)
        if hard and not self._is_system_generated(collection, meta):
            raise PermissionDeniedError("仅系统通道允许硬删除", resource_id=resource_id)
        _check_match(resource.etag, meta.if_match)

        if hard:
            href = resource.href
            etag = resource.etag
            deleted_id = resource.id
            component_type = resource.component_type
            await self._clear_projections(session, collection, resource)
            seq = await self.sync.append(
                session,
                collection_id=collection.id,
                resource_id=deleted_id,
                href=href,
                change_type=JournalChangeType.DELETE,
                etag=etag,
            )
            await session.delete(resource)
            await session.flush()
            await self._maybe_enqueue_highlights(session, collection, deleted_id, meta)
            self._queue_registered_hooks(
                session, user_id=collection.user_id, component_type=component_type
            )
            return seq

        now = self._clock.now()
        # 同 href 重建会复用行和 UID，代次使旧快照无法认领新资源。
        resource.generation += 1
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
        await self._maybe_enqueue_highlights(session, collection, resource.id, meta)
        self._queue_registered_hooks(
            session, user_id=collection.user_id, component_type=resource.component_type
        )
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
        collection = await self._snap_collection(session, resource.collection_id)
        self._assert_write_allowed(collection, meta)
        default_tzid = await self._default_tzid(session, collection.user_id)

        restored_from: int | None
        if version_no is not None:
            source_version = await self.history.get_version(session, resource.id, version_no)
            raw_data = source_version.raw_data
            restored_from = source_version.version_no
        elif collection.source_type == SourceType.GENERATED:
            # 系统生成写入不保存内容历史；软删除保留 raw_data，作为该类资源的恢复源。
            raw_data = resource.raw_data
            restored_from = None
        else:
            source_version = await self.history.last_content(session, resource.id)
            raw_data = source_version.raw_data
            restored_from = source_version.version_no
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
            restored_from=restored_from,
        )
        seq = await self.sync.append(
            session,
            collection_id=collection.id,
            resource_id=resource.id,
            href=resource.href,
            change_type=JournalChangeType.CREATE,
            etag=resource.etag,
        )
        await self._maybe_enqueue_highlights(session, collection, resource.id, meta)
        self._queue_registered_hooks(
            session, user_id=collection.user_id, component_type=resource.component_type
        )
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
        collection = await self._snap_collection(session, resource.collection_id)
        default_tzid = await self._default_tzid(session, collection.user_id)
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

    async def _maybe_enqueue_highlights(
        self,
        session: AsyncSession,
        collection: _CollectionSnap,
        resource_id: int,
        meta: WriteMeta,
    ) -> None:
        if meta.source == ChangeSource.JOB:
            return
        if collection.type != CollectionType.ADDRESSBOOK:
            return
        if collection.source_type != SourceType.LOCAL:
            return
        from meridian.domain.highlights.hooks import enqueue_contact_reconcile

        await enqueue_contact_reconcile(session, resource_id=resource_id, runtime=self._runtime)

    async def _rebuild(
        self,
        session: AsyncSession,
        collection: _CollectionSnap,
        resource: DavResource,
        parsed: _ParsedWrite,
        default_tzid: str,
        *,
        clear: bool = True,
    ) -> None:
        if collection.type == CollectionType.CALENDAR:
            if parsed.ical is None:
                raise InvalidPayloadError("日历资源解析结果缺失")
            await self.events.rebuild_projection(
                session,
                resource,
                parsed.ical,
                default_tzid=default_tzid,
                clear=clear,
            )
        else:
            if parsed.vcard is None:
                raise InvalidPayloadError("联系人资源解析结果缺失")
            await self.contacts.rebuild_projection(session, resource, parsed.vcard)
        if parsed.categories or clear:
            await self.tags.sync_categories(
                session,
                user_id=collection.user_id,
                resource_id=resource.id,
                categories=parsed.categories,
                clear=clear,
            )

    async def _clear_projections(
        self, session: AsyncSession, collection: _CollectionSnap, resource: DavResource
    ) -> None:
        await self.events.clear_projection(session, resource.id)
        await self.contacts.clear_projection(session, resource.id)
        await self.tags.sync_categories(
            session, user_id=collection.user_id, resource_id=resource.id, categories=[]
        )


def _content_type(collection: _CollectionSnap) -> str:
    if collection.type == CollectionType.CALENDAR:
        return "text/calendar"
    return "text/vcard"


def _compat_merge(collection: _CollectionSnap, old: bytes, new: bytes) -> bytes:
    if collection.type == CollectionType.CALENDAR:
        return merge_ical(old, new)
    return merge_vcard(old, new)


def _parse_write(collection: _CollectionSnap, payload: bytes, default_tzid: str) -> _ParsedWrite:
    canonical = canonical_bytes(payload)
    stored = canonical.decode("utf-8")
    digest = content_hash(canonical)
    etag = etag_for(digest)
    if collection.type == CollectionType.CALENDAR:
        parsed = parse_ical(canonical, default_tzid=default_tzid)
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
    parsed_c = parse_vcard(canonical)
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
