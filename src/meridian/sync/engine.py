"""外部 CalDAV → 本地：拉取引擎。

远端错误记入 last_error 后返回，不抛给 job。Job 层重试只覆盖本进程的程序错误。
首次全量与后续增量走同一套代码：空 sync-token 即全量 listing。
"""

from __future__ import annotations  # noqa: I001 - 遵循仓库 AGENTS 的 from 导入顺序

from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
import hashlib

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
import httpx

from meridian.core.clock import get_clock
from meridian.core.errors import (
    ConflictError,
    InvalidPayloadError,
    MeridianError,
    NotFoundError,
    ResourceTooLargeError,
    UnsupportedComponentError,
)
from meridian.core.ids import is_valid_href, new_href, new_rest_href, new_uid
from meridian.core.logging import get_logger
from meridian.dav.webdav.xml import NS_DAV
from meridian.db.models.collection import DavCollection
from meridian.db.models.resource import DavResource
from meridian.db.session import session_scope
from meridian.db.types import (
    ActorType,
    ChangeSource,
    CollectionType,
    ExternalKind,
    SourceType,
    SyncRunOutcome,
)
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.external_sources.repository import ExternalSourceRepository
from meridian.domain.external_sources.runs import ExternalSyncRunService
from meridian.domain.external_sources.schemas import RemoteCollectionHint
from meridian.domain.external_sources.service import ExternalSourceService
from meridian.domain.imex.split import split_ics
from meridian.domain.resources.repository import ResourceRepository
from meridian.domain.resources.schemas import WriteMeta
from meridian.domain.resources.service import ResourceService
from meridian.formats.ical.serialize import serialize as serialize_ical
from meridian.formats.ical.structure import find_main_components, parse_tree
from meridian.sync.client import (
    CalDavClient,
    DavClientError,
    DavTimeoutError,
    build_calendar_multiget,
    build_propfind,
    build_sync_collection,
)
from meridian.sync.credentials import decrypt_secret
from meridian.sync.discovery import RemoteCalendar, discover_calendars
from meridian.sync.ics_feed import IcsFeedError, fetch_ics_feed
from meridian.sync.multistatus import MsResponse, MultiStatus, href_filename

log = get_logger(__name__)

_WRITE_BATCH = 20
_ETAG_PROPS: tuple[tuple[str, str], ...] = (
    (NS_DAV, "getetag"),
    (NS_DAV, "resourcetype"),
)
_DATA_ERRORS = (
    InvalidPayloadError,
    UnsupportedComponentError,
    ResourceTooLargeError,
    ConflictError,
)


@dataclass(frozen=True, slots=True)
class SyncRunResult:
    """单轮 ``sync_source`` 的汇总。``error`` 非空表示远端失败（已 record_failure）。"""

    source_id: int
    more_pending: bool
    resources_written: int
    resources_deleted: int
    bytes_fetched: int
    skipped_malformed: int
    error: str | None
    created_count: int = 0
    updated_count: int = 0


@dataclass(frozen=True, slots=True)
class _SourceSnap:
    id: int
    user_id: int
    kind: str
    base_url: str
    username: str | None
    password: str | None
    feed_url: str | None
    target_collection_id: int | None
    conflict_policy: str
    remote_etag: str | None
    remote_last_modified: str | None


@dataclass(frozen=True, slots=True)
class _MappedCollection:
    id: int
    remote_href: str
    local_collection_id: int
    remote_sync_token: str | None
    last_sync_at_set: bool


@dataclass(frozen=True, slots=True)
class _LocalSnap:
    id: int
    href: str
    external_href: str | None
    external_etag: str | None


@dataclass
class _RunState:
    written: int = 0
    created: int = 0
    updated: int = 0
    deleted: int = 0
    bytes_fetched: int = 0
    skipped_malformed: int = 0
    more_pending: bool = False
    hit_local_cap: bool = False
    error: str | None = None


@dataclass
class _FetchItem:
    remote_href: str
    etag: str | None
    body: bytes | None = None


class _SyncUnavailable(Exception):
    """远端请求期间源被删除或账号停用，终止同步并保留原有失败计数。"""


class SyncEngine:
    """按源拉取远端日历并写入 ``source_type=external`` 的本地集合。"""

    def __init__(
        self,
        factory: async_sessionmaker[AsyncSession],
        *,
        runtime: RuntimeSettings,
        app_secret: str,
    ) -> None:
        self._factory = factory
        self._runtime = runtime
        self._app_secret = app_secret
        self._sources = ExternalSourceService()
        self._source_rows = ExternalSourceRepository()
        self._runs = ExternalSyncRunService()
        self._repo = ResourceRepository()

    async def sync_source(self, source_id: int, *, force: bool = False) -> SyncRunResult:
        """同步一个外部源。远端错误记入 last_error 后返回，不抛给 job。

        more_pending=True 表示触及单轮上限或服务端 truncated，调用方应立即再入队；
        此时不要 record_success。触及本引擎资源/字节上限时不要推进 remote_sync_token；
        服务端 truncated 则应保存新 token 以便续传。
        """
        loaded = await self._load_source(source_id, force=force)
        if isinstance(loaded, SyncRunResult):
            return loaded
        snap = loaded
        started_at = get_clock().now()
        state = _RunState()
        timeout = float(self._runtime.sync.request_timeout_seconds)
        try:
            if snap.kind == ExternalKind.ICS:
                await self._sync_ics_feed(snap, state, force=force, timeout_seconds=timeout)
            else:
                async with CalDavClient(
                    base_url=snap.base_url,
                    username=snap.username,
                    password=snap.password,
                    timeout_seconds=timeout,
                ) as client:
                    remotes = await discover_calendars(client, snap.base_url)
                    mapped = await self._reconcile(snap, remotes)
                    log.info(
                        "meridian.sync.start",
                        source_id=snap.id,
                        collections=len(mapped),
                    )
                    remote_by_href = {cal.href: cal for cal in remotes}
                    for collection in mapped:
                        if state.hit_local_cap:
                            break
                        await self._sync_collection(
                            client,
                            snap=snap,
                            mapped=collection,
                            remotes=remote_by_href,
                            state=state,
                        )
        except _SyncUnavailable:
            state.more_pending = False
            state.error = "外部源不可用"
            return self._finish(snap.id, state)
        except (DavClientError, DavTimeoutError) as exc:
            state.error = _format_remote_error(exc)
        except IcsFeedError as exc:
            state.error = str(exc)
        except MeridianError as exc:
            state.error = exc.message

        if state.error is not None:
            await self._record_failure(snap.id, state.error)
            await self._record_run(snap.id, state, started_at)
            return self._finish(snap.id, state)
        if state.more_pending:
            await self._record_run(snap.id, state, started_at)
            return self._finish(snap.id, state)
        await self._record_success(snap.id)
        await self._record_run(snap.id, state, started_at)
        return self._finish(snap.id, state)

    def _finish(self, source_id: int, state: _RunState) -> SyncRunResult:
        log.info(
            "meridian.sync.done",
            source_id=source_id,
            written=state.written,
            deleted=state.deleted,
            more_pending=state.more_pending,
        )
        return SyncRunResult(
            source_id=source_id,
            more_pending=state.more_pending,
            resources_written=state.written,
            resources_deleted=state.deleted,
            bytes_fetched=state.bytes_fetched,
            skipped_malformed=state.skipped_malformed,
            error=state.error,
            created_count=state.created,
            updated_count=state.updated,
        )

    async def _load_source(
        self, source_id: int, *, force: bool = False
    ) -> _SourceSnap | SyncRunResult:
        async with session_scope(self._factory) as session:
            row = await self._source_rows.get_for_sync(session, source_id)
            if row is None:
                return SyncRunResult(
                    source_id=source_id,
                    more_pending=False,
                    resources_written=0,
                    resources_deleted=0,
                    bytes_fetched=0,
                    skipped_malformed=0,
                    error="外部源不存在",
                )
            if not row.enabled and not force:
                return SyncRunResult(
                    source_id=source_id,
                    more_pending=False,
                    resources_written=0,
                    resources_deleted=0,
                    bytes_fetched=0,
                    skipped_malformed=0,
                    error="外部源未启用",
                )
            feed_url: str | None = None
            password: str | None = None
            if row.kind == ExternalKind.ICS:
                if row.encrypted_url is not None:
                    try:
                        feed_url = decrypt_secret(row.encrypted_url, app_secret=self._app_secret)
                    except InvalidPayloadError:
                        feed_url = None
            else:
                password = await self._sources.decrypt_password(
                    session, row, app_secret=self._app_secret
                )
            return _SourceSnap(
                id=row.id,
                user_id=row.user_id,
                kind=str(row.kind),
                base_url=row.base_url,
                username=row.username,
                password=password,
                feed_url=feed_url,
                target_collection_id=row.target_collection_id,
                conflict_policy=row.conflict_policy,
                remote_etag=row.remote_etag,
                remote_last_modified=row.remote_last_modified,
            )

    @asynccontextmanager
    async def _write_session(self, source_id: int | None) -> AsyncIterator[AsyncSession]:
        # 网络请求期间不持有数据库事务，落库前须重新检查账号。
        async with session_scope(self._factory) as session:
            if source_id is None or not await self._source_rows.lock_active_owner(
                session, source_id
            ):
                raise _SyncUnavailable
            yield session

    async def _sync_ics_feed(
        self,
        snap: _SourceSnap,
        state: _RunState,
        *,
        force: bool,
        timeout_seconds: float,
    ) -> None:
        """拉取并以完整远端快照对账单个 ICS 订阅。"""
        if not snap.feed_url:
            raise InvalidPayloadError("ICS 订阅地址无法解密")
        if snap.target_collection_id is None:
            raise InvalidPayloadError("ICS 订阅目标日历缺失")
        response = await fetch_ics_feed(
            snap.feed_url,
            timeout_seconds=timeout_seconds,
            max_bytes=self._runtime.sync.max_bytes_per_run,
            etag=snap.remote_etag,
            last_modified=snap.remote_last_modified,
        )
        state.bytes_fetched = len(response.body)
        if response.not_modified:
            await self._record_ics_not_modified(
                snap,
                response_etag=response.etag,
                response_last_modified=response.last_modified,
                force=force,
            )
            return
        await self._apply_ics_snapshot(
            snap,
            response.body,
            response_etag=response.etag,
            response_last_modified=response.last_modified,
            state=state,
            force=force,
        )

    async def _record_ics_not_modified(
        self,
        snap: _SourceSnap,
        *,
        response_etag: str | None,
        response_last_modified: str | None,
        force: bool,
    ) -> None:
        if snap.target_collection_id is None:
            raise InvalidPayloadError("ICS 订阅目标日历缺失")
        async with self._write_session(snap.id) as session:
            source = await self._source_rows.get_for_update(session, snap.id)
            if (
                source is None
                or source.deleted_at is not None
                or source.kind != ExternalKind.ICS
                or (not source.enabled and not force)
                or source.target_collection_id != snap.target_collection_id
            ):
                raise NotFoundError("ICS 订阅已停用或不存在", source_id=snap.id)
            collection = await session.get(DavCollection, snap.target_collection_id)
            if (
                collection is None
                or collection.deleted_at is not None
                or collection.user_id != snap.user_id
                or collection.type != CollectionType.CALENDAR
                or collection.source_type != SourceType.LOCAL
            ):
                raise NotFoundError(
                    "ICS 订阅目标日历不存在", collection_id=snap.target_collection_id
                )
            source.remote_etag = response_etag
            source.remote_last_modified = response_last_modified

    async def _apply_ics_snapshot(
        self,
        snap: _SourceSnap,
        payload: bytes,
        *,
        response_etag: str | None,
        response_last_modified: str | None,
        state: _RunState,
        force: bool,
    ) -> None:
        if snap.target_collection_id is None:
            raise InvalidPayloadError("ICS 订阅目标日历缺失")
        pieces = split_ics(payload, allow_empty=True)
        if len(pieces) > self._runtime.sync.max_resources_per_run:
            raise InvalidPayloadError(
                "ICS 资源数超过单轮同步上限",
                count=len(pieces),
                limit=self._runtime.sync.max_resources_per_run,
            )
        if snap.conflict_policy not in {"skip", "overwrite", "duplicate"}:
            raise InvalidPayloadError("ICS 订阅的 UID 冲突策略无效")

        created = updated = deleted = skipped = 0
        async with self._write_session(snap.id) as session:
            source = await self._source_rows.get_for_update(session, snap.id)
            if (
                source is None
                or source.deleted_at is not None
                or source.kind != ExternalKind.ICS
                or (not source.enabled and not force)
                or source.target_collection_id != snap.target_collection_id
            ):
                raise NotFoundError("ICS 订阅已停用或不存在", source_id=snap.id)
            collection = await session.get(DavCollection, snap.target_collection_id)
            if (
                collection is None
                or collection.deleted_at is not None
                or collection.user_id != snap.user_id
                or collection.type != CollectionType.CALENDAR
                or collection.source_type != SourceType.LOCAL
            ):
                raise NotFoundError(
                    "ICS 订阅目标日历不存在", collection_id=snap.target_collection_id
                )

            existing_rows = await self._repo.list_for_external_source(
                session,
                snap.id,
                for_update=True,
            )
            existing_by_href: dict[str, DavResource] = {}
            for row in existing_rows:
                if row.external_href is None:
                    continue
                previous = existing_by_href.get(row.external_href)
                if previous is None or row.collection_id == snap.target_collection_id:
                    existing_by_href[row.external_href] = row
            present: set[str] = set()
            operation_count = 0
            resource_service = ResourceService(self._runtime)
            meta = WriteMeta(
                actor_type=ActorType.EXTERNAL,
                actor_id=snap.id,
                source=ChangeSource.SYNC,
            )

            for remote_uid, body in pieces:
                external_href = _ics_external_href(snap.id, remote_uid)
                existing = existing_by_href.get(external_href)
                conflict: DavResource | None = None
                stored_body = body
                moved = False
                if existing is not None and existing.collection_id != snap.target_collection_id:
                    if existing.deleted_at is None:
                        await resource_service.move(
                            session,
                            resource_id=existing.id,
                            dest_collection_id=snap.target_collection_id,
                            meta=meta,
                        )
                        moved = True
                    else:
                        existing = None
                if existing is not None:
                    if snap.conflict_policy == "duplicate":
                        stored_body = _retarget_ical_uid(body, existing.uid or new_uid())
                    elif existing.uid != remote_uid:
                        stored_body = _retarget_ical_uid(body, remote_uid)
                else:
                    conflict = await self._repo.get_live_by_uid(
                        session, snap.target_collection_id, remote_uid
                    )
                    if conflict is not None:
                        if snap.conflict_policy == "skip":
                            skipped += 1
                            continue
                        if snap.conflict_policy == "overwrite":
                            existing = conflict
                        else:
                            stored_body = _retarget_ical_uid(body, new_uid())

                target_href = (
                    existing.href if existing is not None else new_rest_href(addressbook=False)
                )
                result = await resource_service.put(
                    session,
                    collection_id=snap.target_collection_id,
                    href=target_href,
                    raw_data=stored_body,
                    external_source_id=snap.id,
                    external_href=external_href,
                    external_etag=hashlib.sha256(body).hexdigest(),
                    meta=meta,
                    loaded=existing,
                    skip_lookup=True,
                )
                if not result.idempotent or moved:
                    operation_count += 1
                    if operation_count > self._runtime.sync.max_resources_per_run:
                        raise InvalidPayloadError(
                            "ICS 变更数超过单轮同步上限",
                            limit=self._runtime.sync.max_resources_per_run,
                        )
                    if result.created:
                        created += 1
                    else:
                        updated += 1
                present.add(external_href)

            for row in existing_rows:
                if (
                    row.external_href is not None
                    and row.external_href not in present
                    and row.deleted_at is None
                ):
                    operation_count += 1
                    if operation_count > self._runtime.sync.max_resources_per_run:
                        raise InvalidPayloadError(
                            "ICS 变更数超过单轮同步上限",
                            limit=self._runtime.sync.max_resources_per_run,
                        )
                    await resource_service.delete(session, resource_id=row.id, meta=meta)
                    deleted += 1

            source.remote_etag = response_etag
            source.remote_last_modified = response_last_modified

        state.created += created
        state.updated += updated
        state.deleted += deleted
        state.written += created + updated
        log.info(
            "meridian.sync.ics.done",
            source_id=snap.id,
            created=created,
            updated=updated,
            deleted=deleted,
            skipped=skipped,
        )

    async def _reconcile(
        self, snap: _SourceSnap, remotes: Sequence[RemoteCalendar]
    ) -> list[_MappedCollection]:
        hints = [
            RemoteCollectionHint(
                href=cal.href,
                display_name=cal.display_name,
                ctag=cal.ctag,
                sync_token=cal.sync_token,
                supports_sync_collection=cal.supports_sync_collection,
                components=cal.components,
            )
            for cal in remotes
        ]
        async with self._write_session(snap.id) as session:
            views = await self._sources.reconcile_collections(
                session,
                user_id=snap.user_id,
                source_id=snap.id,
                remotes=hints,
                runtime=self._runtime,
            )
        mapped: list[_MappedCollection] = []
        for view in views:
            if not view.enabled or view.local_collection_id is None:
                continue
            mapped.append(
                _MappedCollection(
                    id=view.id,
                    remote_href=view.remote_href,
                    local_collection_id=view.local_collection_id,
                    remote_sync_token=view.remote_sync_token,
                    last_sync_at_set=view.last_sync_at is not None,
                )
            )
        return mapped

    async def _sync_collection(
        self,
        client: CalDavClient,
        *,
        snap: _SourceSnap,
        mapped: _MappedCollection,
        remotes: dict[str, RemoteCalendar],
        state: _RunState,
    ) -> None:
        remote = _calendar_for(mapped.remote_href, remotes)
        supports = mapped.remote_sync_token is not None or (
            remote is not None and remote.supports_sync_collection
        )
        live = await self._load_live(mapped.local_collection_id)
        if supports:
            await self._sync_via_report(
                client,
                snap=snap,
                mapped=mapped,
                remote=remote,
                live=live,
                state=state,
            )
            return
        log.info(
            "meridian.sync.etag_fallback",
            source_id=snap.id,
            collection_id=mapped.id,
        )
        await self._sync_via_etag(
            client,
            snap=snap,
            mapped=mapped,
            remote=remote,
            live=live,
            state=state,
        )

    async def _sync_via_report(
        self,
        client: CalDavClient,
        *,
        snap: _SourceSnap,
        mapped: _MappedCollection,
        remote: RemoteCalendar | None,
        live: dict[str, _LocalSnap],
        state: _RunState,
    ) -> None:
        # 从未同步过的集合必须用空 token 做全量。reconcile 可能写入发现阶段的
        # sync-token（集合「当前」状态），拿它去做 REPORT 会漏掉已有资源。
        sent_token = "" if not mapped.last_sync_at_set else (mapped.remote_sync_token or "")
        token_reset = False
        try:
            listing = await client.report(mapped.remote_href, build_sync_collection(sent_token))
        except DavClientError as exc:
            if not exc.detail.get("valid_sync_token"):
                raise
            log.info(
                "meridian.sync.token_reset",
                source_id=snap.id,
                collection_id=mapped.id,
            )
            token_reset = True
            listing = await client.report(mapped.remote_href, build_sync_collection(""))
        incremental_ok = bool(sent_token) and not token_reset
        if incremental_ok:
            log.info(
                "meridian.sync.incremental",
                source_id=snap.id,
                collection_id=mapped.id,
            )
        await self._apply_listing(
            client,
            snap=snap,
            mapped=mapped,
            live=live,
            listing=listing,
            incremental_ok=incremental_ok,
            state=state,
            ctag=remote.ctag if remote is not None else None,
        )

    async def _sync_via_etag(
        self,
        client: CalDavClient,
        *,
        snap: _SourceSnap,
        mapped: _MappedCollection,
        remote: RemoteCalendar | None,
        live: dict[str, _LocalSnap],
        state: _RunState,
    ) -> None:
        listing = await client.propfind(
            mapped.remote_href,
            depth=1,
            body=build_propfind(_ETAG_PROPS),
        )
        ctag = remote.ctag if remote is not None else None
        for resp in listing.responses:
            if _is_self(resp, mapped.remote_href) and resp.ctag:
                ctag = resp.ctag
                break
        await self._apply_listing(
            client,
            snap=snap,
            mapped=mapped,
            live=live,
            listing=listing,
            incremental_ok=False,
            state=state,
            ctag=ctag,
        )

    async def _apply_listing(
        self,
        client: CalDavClient,
        *,
        snap: _SourceSnap,
        mapped: _MappedCollection,
        live: dict[str, _LocalSnap],
        listing: MultiStatus,
        incremental_ok: bool,
        state: _RunState,
        ctag: str | None,
    ) -> None:
        remote_live, reported_deletes, fetches = _plan_changes(
            listing,
            collection_href=mapped.remote_href,
            live=live,
        )
        delete_ids: list[int] = []
        seen_ids: set[int] = set()

        def _queue_delete(resource_id: int) -> None:
            if resource_id in seen_ids:
                return
            seen_ids.add(resource_id)
            delete_ids.append(resource_id)

        for href in reported_deletes:
            local = live.get(href)
            if local is not None:
                _queue_delete(local.id)
        if not incremental_ok:
            for href, local in live.items():
                if href not in remote_live:
                    _queue_delete(local.id)

        meta = WriteMeta(
            actor_type=ActorType.EXTERNAL,
            actor_id=snap.id,
            source=ChangeSource.SYNC,
        )
        await self._apply_deletes(delete_ids, meta=meta, state=state)
        await self._apply_fetches(
            client,
            collection_url=mapped.remote_href,
            local_collection_id=mapped.local_collection_id,
            items=fetches,
            meta=meta,
            state=state,
        )
        if state.hit_local_cap:
            return
        # RFC 6578 truncated 响应带有新 sync-token，用于续传，必须保存，
        # 否则下一轮会重复处理本页已应用的变更。这与本引擎的
        # max_resources_per_run / max_bytes_per_run 不同：触达本地上限时
        # 不得推进 token。
        await self._save_collection_progress(
            snap,
            mapped,
            sync_token=listing.sync_token,
            ctag=ctag,
        )
        if listing.truncated:
            state.more_pending = True

    async def _apply_deletes(
        self,
        resource_ids: Sequence[int],
        *,
        meta: WriteMeta,
        state: _RunState,
    ) -> None:
        pending = list(resource_ids)
        while pending:
            if self._would_exceed_resources(state):
                state.more_pending = True
                state.hit_local_cap = True
                return
            take_n = min(_WRITE_BATCH, len(pending), self._resource_slots(state))
            if take_n <= 0:
                state.more_pending = True
                state.hit_local_cap = True
                return
            batch = pending[:take_n]
            pending = pending[take_n:]
            async with self._write_session(meta.actor_id) as session:
                resources = ResourceService(self._runtime)
                for resource_id in batch:
                    if self._would_exceed_resources(state):
                        state.more_pending = True
                        state.hit_local_cap = True
                        return
                    try:
                        await resources.delete(session, resource_id=resource_id, meta=meta)
                    except NotFoundError:
                        continue
                    state.deleted += 1

    async def _apply_fetches(
        self,
        client: CalDavClient,
        *,
        collection_url: str,
        local_collection_id: int,
        items: Sequence[_FetchItem],
        meta: WriteMeta,
        state: _RunState,
    ) -> None:
        pending = list(items)
        batch_size = self._runtime.sync.multiget_batch_size
        while pending:
            if self._would_exceed_resources(state):
                state.more_pending = True
                state.hit_local_cap = True
                return
            take_n = min(batch_size, len(pending), self._resource_slots(state))
            if take_n <= 0:
                state.more_pending = True
                state.hit_local_cap = True
                return
            batch = pending[:take_n]
            pending = pending[take_n:]
            need_fetch = [item.remote_href for item in batch if item.body is None]
            bodies = await self._fetch_bodies(client, collection_url, need_fetch)
            ready: list[tuple[_FetchItem, bytes, str | None]] = []
            for item in batch:
                body = item.body
                etag = item.etag
                if body is None:
                    fetched = bodies.get(item.remote_href)
                    if fetched is None:
                        state.skipped_malformed += 1
                        log.warning("meridian.sync.malformed", href=item.remote_href)
                        continue
                    body, etag = fetched
                if self._would_exceed_bytes(state, len(body)):
                    state.more_pending = True
                    state.hit_local_cap = True
                    return
                state.bytes_fetched += len(body)
                ready.append((item, body, etag if etag is not None else item.etag))
            if not ready:
                continue
            async with self._write_session(meta.actor_id) as session:
                resources = ResourceService(self._runtime)
                for item, body, etag in ready:
                    if self._would_exceed_resources(state):
                        state.more_pending = True
                        state.hit_local_cap = True
                        return
                    local_href = await self._resolve_local_href(
                        session, local_collection_id, item.remote_href
                    )
                    try:
                        result = await resources.put(
                            session,
                            collection_id=local_collection_id,
                            href=local_href,
                            raw_data=body,
                            external_source_id=meta.actor_id,
                            external_href=item.remote_href,
                            external_etag=etag,
                            meta=meta,
                        )
                    except _DATA_ERRORS:
                        state.skipped_malformed += 1
                        log.warning("meridian.sync.malformed", href=item.remote_href)
                        continue
                    if result.created:
                        state.created += 1
                    elif not result.idempotent:
                        state.updated += 1
                    state.written += 1

    async def _fetch_bodies(
        self,
        client: CalDavClient,
        collection_url: str,
        hrefs: Sequence[str],
    ) -> dict[str, tuple[bytes, str | None]]:
        if not hrefs:
            return {}
        try:
            parsed = await client.report(collection_url, build_calendar_multiget(hrefs))
        except DavClientError:
            return await self._get_each(client, hrefs)
        got: dict[str, tuple[bytes, str | None]] = {}
        missing: list[str] = []
        for href in hrefs:
            resp = _lookup_response(parsed.responses, href)
            if resp is None or resp.is_deleted or resp.status >= 400:
                missing.append(href)
                continue
            if resp.calendar_data is None:
                missing.append(href)
                continue
            got[href] = (resp.calendar_data.encode("utf-8"), resp.etag)
        if missing:
            got.update(await self._get_each(client, missing))
        return got

    async def _get_each(
        self, client: CalDavClient, hrefs: Sequence[str]
    ) -> dict[str, tuple[bytes, str | None]]:
        got: dict[str, tuple[bytes, str | None]] = {}
        for href in hrefs:
            try:
                body = await client.get(href)
            except DavClientError as exc:
                status = exc.detail.get("status_code")
                if status in {404, 410}:
                    log.warning("meridian.sync.malformed", href=href)
                    continue
                raise
            got[href] = (body, None)
        return got

    async def _resolve_local_href(
        self, session: AsyncSession, collection_id: int, remote_href: str
    ) -> str:
        existing = await self._repo.get_by_external_href(session, collection_id, remote_href)
        if existing is not None:
            return existing.href
        candidate = href_filename(remote_href)
        if not is_valid_href(candidate):
            return new_href()
        taken = await self._repo.get_by_href(session, collection_id, candidate)
        if taken is None:
            return candidate
        if taken.deleted_at is None:
            if taken.external_href == remote_href:
                return candidate
            return new_href()
        if taken.external_href in (None, remote_href):
            return candidate
        return new_href()

    async def _load_live(self, collection_id: int) -> dict[str, _LocalSnap]:
        async with session_scope(self._factory) as session:
            rows = await self._repo.list_live(session, collection_id)
        result: dict[str, _LocalSnap] = {}
        for row in rows:
            snap = _LocalSnap(
                id=row.id,
                href=row.href,
                external_href=row.external_href,
                external_etag=row.external_etag,
            )
            if row.external_href:
                result[row.external_href] = snap
            else:
                result[f"#unmapped:{row.id}"] = snap
        return result

    async def _save_collection_progress(
        self,
        snap: _SourceSnap,
        mapped: _MappedCollection,
        *,
        sync_token: str | None,
        ctag: str | None,
    ) -> None:
        kwargs: dict[str, str | None] = {"last_error": None}
        if sync_token is not None:
            kwargs["remote_sync_token"] = sync_token
        if ctag is not None:
            kwargs["remote_ctag"] = ctag
        async with self._write_session(snap.id) as session:
            await self._sources.record_collection_sync(
                session,
                user_id=snap.user_id,
                source_id=snap.id,
                collection_id=mapped.id,
                **kwargs,
            )

    async def _record_success(self, source_id: int) -> None:
        try:
            async with self._write_session(source_id) as session:
                await self._sources.record_success(session, source_id=source_id)
        except (NotFoundError, _SyncUnavailable):
            return

    async def _record_failure(self, source_id: int, error: str) -> None:
        try:
            async with self._write_session(source_id) as session:
                await self._sources.record_failure(
                    session,
                    source_id=source_id,
                    error=error,
                    runtime=self._runtime,
                )
        except (NotFoundError, _SyncUnavailable):
            return

    async def _record_run(self, source_id: int, state: _RunState, started_at: datetime) -> None:
        if state.error is not None:
            outcome = SyncRunOutcome.FAILURE
        elif state.more_pending:
            outcome = SyncRunOutcome.INCOMPLETE
        else:
            outcome = SyncRunOutcome.SUCCESS
        try:
            async with self._write_session(source_id) as session:
                await self._runs.record(
                    session,
                    source_id=source_id,
                    started_at=started_at,
                    outcome=outcome,
                    created_count=state.created,
                    updated_count=state.updated,
                    deleted_count=state.deleted,
                    error=state.error,
                )
        except (NotFoundError, IntegrityError, _SyncUnavailable):
            return

    def _resource_slots(self, state: _RunState) -> int:
        remaining = self._runtime.sync.max_resources_per_run - state.written - state.deleted
        return max(0, remaining)

    def _would_exceed_resources(self, state: _RunState) -> bool:
        return state.written + state.deleted + 1 > self._runtime.sync.max_resources_per_run

    def _would_exceed_bytes(self, state: _RunState, extra: int) -> bool:
        return state.bytes_fetched + extra > self._runtime.sync.max_bytes_per_run


def _plan_changes(
    listing: MultiStatus,
    *,
    collection_href: str,
    live: dict[str, _LocalSnap],
) -> tuple[dict[str, MsResponse], list[str], list[_FetchItem]]:
    remote_live: dict[str, MsResponse] = {}
    deletes: list[str] = []
    fetches: list[_FetchItem] = []
    for resp in listing.responses:
        if not resp.href.strip():
            continue
        if resp.is_collection or resp.is_calendar or _is_self(resp, collection_href):
            continue
        href = resp.href.strip()
        if resp.is_deleted:
            deletes.append(href)
            continue
        if resp.status >= 400:
            continue
        remote_live[href] = resp
        local = live.get(href)
        if local is not None and resp.etag is not None and local.external_etag == resp.etag:
            continue
        body = resp.calendar_data.encode("utf-8") if resp.calendar_data is not None else None
        fetches.append(_FetchItem(remote_href=href, etag=resp.etag, body=body))
    return remote_live, deletes, fetches


def _calendar_for(href: str, remotes: dict[str, RemoteCalendar]) -> RemoteCalendar | None:
    found = remotes.get(href)
    if found is not None:
        return found
    key = _path_key(href)
    for remote_href, calendar in remotes.items():
        if _path_key(remote_href) == key:
            return calendar
    return None


def _is_self(resp: MsResponse, collection_href: str) -> bool:
    return _path_key(resp.href) == _path_key(collection_href)


def _path_key(href: str) -> str:
    raw = href.strip().split("?", 1)[0].split("#", 1)[0]
    if not raw:
        return "/"
    parsed = httpx.URL(raw)
    path = parsed.path or raw
    collapsed = path.rstrip("/")
    return collapsed or "/"


def _lookup_response(responses: tuple[MsResponse, ...], href: str) -> MsResponse | None:
    stripped = href.strip()
    for resp in responses:
        if resp.href.strip() == stripped:
            return resp
    key = _path_key(href)
    for resp in responses:
        if _path_key(resp.href) == key:
            return resp
    return None


def _format_remote_error(exc: MeridianError) -> str:
    bits = [exc.message]
    status = exc.detail.get("status_code")
    host = exc.detail.get("host")
    path = exc.detail.get("path")
    if isinstance(status, int):
        bits.append(f"status={status}")
    if isinstance(host, str) and host:
        bits.append(f"host={host}")
    if isinstance(path, str) and path:
        bits.append(f"path={path}")
    return " ".join(bits)


def _ics_external_href(source_id: int, uid: str) -> str:
    digest = hashlib.sha256(uid.encode("utf-8")).hexdigest()
    return f"ics:{source_id}:{digest}"


def _retarget_ical_uid(payload: bytes, uid: str) -> bytes:
    tree = parse_tree(payload)
    for component in find_main_components(tree):
        component.replace("UID", uid)
    return serialize_ical(tree)
