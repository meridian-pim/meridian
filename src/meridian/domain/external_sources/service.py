"""外部 CalDAV 源：CRUD、凭证、对账、退避状态机。

事务边界：调用方持有 session。写方法只 flush，不 commit。
View 与对外 dataclass 不含 password / encrypted_credentials。
"""

from __future__ import annotations  # noqa: I001 - 遵循仓库 AGENTS 的 from 导入顺序

from collections.abc import Sequence
from datetime import datetime, timedelta
import re

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import get_clock
from meridian.core.errors import ConflictError, InvalidPayloadError, NotFoundError
from meridian.core.logging import get_logger
from meridian.db.models.collection import DavCollection
from meridian.db.models.external import ExternalCollection, ExternalSource
from meridian.db.types import ActorType, ChangeSource, CollectionType, ExternalKind, SourceType
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import CollectionService
from meridian.domain.external_sources.repository import ExternalSourceRepository
from meridian.domain.external_sources.schemas import (
    ExternalCollectionView,
    ExternalSourceView,
    IcsSubscriptionView,
    RemoteCollectionHint,
    to_collection_view,
    to_view,
)
from meridian.sync.credentials import decrypt_secret, encrypt_secret
from meridian.sync.ics_feed import (
    IcsFeedError,
    ics_url_origin,
    normalize_ics_url,
    redact_ics_url,
)

log = get_logger(__name__)

_MAX_ERROR_LEN = 2000
_MAX_BACKOFF_SHIFT = 31
_MAX_SLUG_ATTEMPTS = 10_000
_DEFAULT_BACKOFF_MAX = 86400
_USERINFO_RE = re.compile(r"(://[^/\s:@]+):([^@/\s]+)@")
_URL_RE = re.compile(r"(?i)\b(?:https?|webcal)://[^\s<>\"']+")
_SECRET_QUERY_RE = re.compile(
    r"(?i)([?&](?:password|passwd|pwd|pass|secret|token|access_token)=)[^&\s#]*"
)


class _Unset:
    __slots__ = ()


_UNSET = _Unset()
UNSET = _UNSET


class ExternalSourceService:
    def __init__(self, collections: CollectionService | None = None) -> None:
        self._repo = ExternalSourceRepository()
        self._collections = collections or CollectionService()

    async def create(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        name: str,
        base_url: str,
        username: str | None,
        password: str | None,
        runtime: RuntimeSettings,
        app_secret: str,
        kind: str = ExternalKind.CALDAV,
        sync_interval_seconds: int | None = None,
    ) -> ExternalSourceView:
        """创建外部 CalDAV 源并加密密码。

        事务边界：调用方持有 session；只 flush，不 commit。
        副作用：插入一条 external_sources；密码只以密文落库，不写日志。
        """
        stripped_name = name.strip()
        if not stripped_name:
            raise InvalidPayloadError("名称不能为空")
        stripped_url = base_url.strip()
        if not stripped_url:
            raise InvalidPayloadError("地址不能为空")
        kind_value = _parse_kind(kind)
        interval = (
            runtime.sync.default_interval_seconds
            if sync_interval_seconds is None
            else _validate_interval(sync_interval_seconds)
        )
        source = ExternalSource(
            user_id=user_id,
            name=stripped_name,
            kind=kind_value,
            base_url=stripped_url,
            username=_normalize_username(username),
            encrypted_credentials=_encrypt_optional(password, app_secret=app_secret),
            sync_interval_seconds=interval,
            enabled=True,
            consecutive_failures=0,
        )
        await self._repo.add(session, source)
        return to_view(source, max_failures=_max_failures(runtime))

    async def update(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        source_id: int,
        runtime: RuntimeSettings,
        app_secret: str,
        name: str | _Unset = _UNSET,
        base_url: str | _Unset = _UNSET,
        username: str | _Unset | None = _UNSET,
        password: str | _Unset | None = _UNSET,
        enabled: bool | _Unset = _UNSET,
        sync_interval_seconds: int | _Unset = _UNSET,
    ) -> ExternalSourceView:
        """更新外部源可写字段。password=UNSET 保留密文；空串清除密文。

        事务边界：调用方持有 session；只 flush，不 commit。
        副作用：更新 external_sources。显式 enabled=True 会清零 consecutive_failures
        与 last_error（用户重新启用已停源）。不写明文密码日志。
        """
        source = await self._require_owned_for_update(session, user_id, source_id)
        if not isinstance(name, _Unset):
            stripped = name.strip()
            if not stripped:
                raise InvalidPayloadError("名称不能为空")
            source.name = stripped
        if not isinstance(base_url, _Unset):
            stripped_url = base_url.strip()
            if not stripped_url:
                raise InvalidPayloadError("地址不能为空")
            source.base_url = stripped_url
        if not isinstance(username, _Unset):
            source.username = _normalize_username(username)
        if not isinstance(password, _Unset):
            source.encrypted_credentials = _encrypt_optional(password, app_secret=app_secret)
        if not isinstance(sync_interval_seconds, _Unset):
            source.sync_interval_seconds = _validate_interval(sync_interval_seconds)
        if not isinstance(enabled, _Unset):
            source.enabled = enabled
            if enabled:
                source.consecutive_failures = 0
                source.last_error = None
        await session.flush()
        return to_view(source, max_failures=_max_failures(runtime))

    async def get_owned(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        source_id: int,
        runtime: RuntimeSettings,
    ) -> ExternalSourceView:
        """按 id 读取当前用户的外部源。跨用户与已删均返回 not_found。

        事务边界：调用方持有 session；只查询。
        副作用：无。
        """
        source = await self._require_owned(session, user_id, source_id)
        return to_view(source, max_failures=_max_failures(runtime))

    async def list_for_user(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        runtime: RuntimeSettings,
    ) -> list[ExternalSourceView]:
        """列出当前用户未删除的外部源。

        事务边界：调用方持有 session；只查询。
        副作用：无。
        """
        max_failures = _max_failures(runtime)
        rows = await self._repo.list_for_user(session, user_id)
        return [
            to_view(row, max_failures=max_failures) for row in rows if row.kind != ExternalKind.ICS
        ]

    async def create_ics_subscription(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        name: str,
        url: str,
        collection_id: int,
        runtime: RuntimeSettings,
        app_secret: str,
        sync_interval_seconds: int | None = None,
        conflict_policy: str = "skip",
    ) -> IcsSubscriptionView:
        """创建周期 ICS 订阅；完整 URL 只以密文保存。"""
        stripped_name = name.strip()
        if not stripped_name:
            raise InvalidPayloadError("订阅名称不能为空")
        try:
            normalized_url = normalize_ics_url(url)
        except IcsFeedError as exc:
            raise InvalidPayloadError(str(exc)) from None
        policy = _validate_conflict_policy(conflict_policy)
        collection = await self._collections.get_owned(session, user_id, collection_id)
        if collection.type != CollectionType.CALENDAR:
            raise InvalidPayloadError("ICS 订阅必须写入日历集合")
        self._collections.assert_writable(collection)
        interval = (
            runtime.sync.default_interval_seconds
            if sync_interval_seconds is None
            else _validate_interval(sync_interval_seconds)
        )
        source = ExternalSource(
            user_id=user_id,
            name=stripped_name,
            kind=ExternalKind.ICS,
            base_url=ics_url_origin(normalized_url),
            encrypted_url=encrypt_secret(normalized_url, app_secret=app_secret),
            target_collection_id=collection.id,
            conflict_policy=policy,
            sync_interval_seconds=interval,
            enabled=True,
            consecutive_failures=0,
        )
        await self._repo.add(session, source)
        return _to_ics_view(
            source,
            url=normalized_url,
            max_failures=_max_failures(runtime),
        )

    async def list_ics_subscriptions(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        runtime: RuntimeSettings,
        app_secret: str,
    ) -> list[IcsSubscriptionView]:
        """列出用户的 ICS 订阅摘要，不返回完整 URL。"""
        rows = await self._repo.list_for_user(session, user_id, kind=ExternalKind.ICS)
        return [
            _to_ics_view(
                row,
                url=_decrypt_ics_url(row, app_secret=app_secret),
                max_failures=_max_failures(runtime),
            )
            for row in rows
        ]

    async def get_ics_subscription(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        source_id: int,
        runtime: RuntimeSettings,
        app_secret: str,
    ) -> IcsSubscriptionView:
        """读取当前用户的单个 ICS 订阅安全摘要。"""
        source = await self._repo.get(session, source_id)
        if (
            source is None
            or source.deleted_at is not None
            or source.user_id != user_id
            or source.kind != ExternalKind.ICS
        ):
            raise NotFoundError("ICS 订阅不存在", source_id=source_id)
        return _to_ics_view(
            source,
            url=_decrypt_ics_url(source, app_secret=app_secret),
            max_failures=_max_failures(runtime),
        )

    async def update_ics_subscription(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        source_id: int,
        runtime: RuntimeSettings,
        app_secret: str,
        name: str | _Unset = _UNSET,
        enabled: bool | _Unset = _UNSET,
        sync_interval_seconds: int | _Unset = _UNSET,
    ) -> IcsSubscriptionView:
        """更新 ICS 订阅名称、启用状态或同步间隔。"""
        source = await self._require_ics_for_update(session, user_id, source_id)
        if not isinstance(name, _Unset):
            stripped = name.strip() if isinstance(name, str) else ""
            if not stripped:
                raise InvalidPayloadError("订阅名称不能为空")
            source.name = stripped
        if not isinstance(sync_interval_seconds, _Unset):
            if not isinstance(sync_interval_seconds, int):
                raise InvalidPayloadError("同步间隔必须为正整数")
            source.sync_interval_seconds = _validate_interval(sync_interval_seconds)
        if not isinstance(enabled, _Unset):
            if not isinstance(enabled, bool):
                raise InvalidPayloadError("enabled 必须为布尔值")
            source.enabled = enabled
            if enabled:
                source.consecutive_failures = 0
                source.last_error = None
        await session.flush()
        return _to_ics_view(
            source,
            url=_decrypt_ics_url(source, app_secret=app_secret),
            max_failures=_max_failures(runtime),
        )

    async def unsubscribe_ics(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        source_id: int,
        delete_events: bool,
        runtime: RuntimeSettings,
    ) -> None:
        """退订单个 ICS 源，并按用户选择删除或解除事件来源关联。"""
        from sqlalchemy import select

        from meridian.db.models.resource import DavResource
        from meridian.domain.resources.schemas import WriteMeta
        from meridian.domain.resources.service import ResourceService

        source = await self._require_ics_for_update(session, user_id, source_id)
        managed = list(
            (
                await session.scalars(
                    select(DavResource)
                    .where(DavResource.external_source_id == source.id)
                    .with_for_update()
                )
            ).all()
        )
        if delete_events:
            resources = ResourceService(runtime)
            meta = WriteMeta(
                actor_type=ActorType.EXTERNAL,
                actor_id=source.id,
                source=ChangeSource.SYNC,
            )
            for resource in managed:
                if resource.deleted_at is None:
                    await resources.delete(session, resource_id=resource.id, meta=meta)
        for resource in managed:
            resource.external_source_id = None
            resource.external_href = None
            resource.external_etag = None
        source.enabled = False
        source.deleted_at = get_clock().now()
        source.encrypted_url = None
        source.remote_etag = None
        source.remote_last_modified = None
        await session.flush()

    async def soft_delete(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        source_id: int,
        runtime: RuntimeSettings,
    ) -> None:
        """软删除外部源，并退订其本地镜像日历。

        事务边界：调用方持有 session；只 flush，不 commit。
        副作用：源标记 deleted_at；对每条带 local_collection_id 的
        ExternalCollection 调用 CollectionService.soft_delete（已不存在则忽略
        NotFoundError）。ExternalCollection 行保留作审计，不删除。
        """
        source = await self._require_owned_for_update(session, user_id, source_id)
        collections = await self._repo.list_collections(session, source.id)
        source.deleted_at = get_clock().now()
        await session.flush()
        for collection in collections:
            if collection.local_collection_id is None:
                continue
            try:
                await self._collections.soft_delete(
                    session, collection.local_collection_id, runtime=runtime
                )
            except NotFoundError:
                continue

    async def list_collections(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        source_id: int,
    ) -> list[ExternalCollectionView]:
        """列出源下全部 ExternalCollection（含已禁用）。不含已消失远端的自动清理。

        事务边界：调用方持有 session；只查询。
        副作用：无。
        """
        source = await self._require_owned(session, user_id, source_id)
        rows = await self._repo.list_collections(session, source.id)
        return [to_collection_view(row) for row in rows]

    async def set_collection_enabled(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        source_id: int,
        collection_id: int,
        enabled: bool,
    ) -> ExternalCollectionView:
        """启用或禁用一条外部集合映射。不改本地 DavCollection。

        事务边界：调用方持有 session；只 flush，不 commit。
        副作用：更新 external_collections.enabled。
        """
        source = await self._require_owned(session, user_id, source_id)
        collection = await self._repo.get_collection_for_update(session, collection_id)
        if collection is None or collection.source_id != source.id:
            raise NotFoundError("外部集合不存在", collection_id=collection_id)
        collection.enabled = enabled
        await session.flush()
        return to_collection_view(collection)

    async def record_collection_sync(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        source_id: int,
        collection_id: int,
        remote_sync_token: str | _Unset | None = _UNSET,
        remote_ctag: str | _Unset | None = _UNSET,
        last_error: str | _Unset | None = _UNSET,
    ) -> ExternalCollectionView:
        """持久化一次外部集合同步进度（token / ctag / 错误）。

        事务边界：调用方持有 session；只 flush，不 commit。
        副作用：FOR UPDATE 锁定 ExternalCollection；按参数更新 token、ctag、
        last_error，并写入 last_sync_at。未传入的字段保持原值。
        """
        source = await self._require_owned(session, user_id, source_id)
        collection = await self._repo.get_collection_for_update(session, collection_id)
        if collection is None or collection.source_id != source.id:
            raise NotFoundError("外部集合不存在", collection_id=collection_id)
        if not isinstance(remote_sync_token, _Unset):
            collection.remote_sync_token = remote_sync_token
        if not isinstance(remote_ctag, _Unset):
            collection.remote_ctag = remote_ctag
        if not isinstance(last_error, _Unset):
            collection.last_error = None if last_error is None else _sanitize_error(last_error)
        collection.last_sync_at = get_clock().now()
        await session.flush()
        return to_collection_view(collection)

    async def decrypt_password(
        self,
        session: AsyncSession,
        row_or_id: ExternalSource | int,
        *,
        app_secret: str,
    ) -> str | None:
        """解密外部源密码。供同步引擎/作业使用，REST 响应不得调用。

        事务边界：调用方持有 session；只查询。
        副作用：无。返回明文，调用方不得写入日志或 View。无密文时返回 None。
        """
        if isinstance(row_or_id, int):
            row = await self._repo.get(session, row_or_id)
            if row is None:
                raise NotFoundError("外部源不存在", source_id=row_or_id)
        else:
            row = row_or_id
        blob = row.encrypted_credentials
        if blob is None:
            return None
        return decrypt_secret(blob, app_secret=app_secret)

    def effective_interval_seconds(
        self, source: ExternalSource, *, runtime: RuntimeSettings
    ) -> int:
        """计算含指数退避的同步间隔。consecutive_failures==0 时用源自身间隔。

        事务边界：无 IO。
        副作用：无。
        """
        base = source.sync_interval_seconds
        if source.consecutive_failures <= 0:
            return base
        backoff_max = _backoff_max_seconds(runtime)
        exp = min(source.consecutive_failures, _MAX_BACKOFF_SHIFT)
        scaled = base * (1 << exp)
        return min(scaled, backoff_max)

    def is_due(
        self,
        source: ExternalSource,
        *,
        runtime: RuntimeSettings,
        now: datetime | None = None,
    ) -> bool:
        """源是否到达下一次同步时间。未启用或已删除为 False。

        事务边界：无 IO。
        副作用：无。
        """
        if not source.enabled or source.deleted_at is not None:
            return False
        if source.last_sync_at is None:
            return True
        instant = now if now is not None else get_clock().now()
        interval = self.effective_interval_seconds(source, runtime=runtime)
        return instant >= source.last_sync_at + timedelta(seconds=interval)

    async def list_due(
        self,
        session: AsyncSession,
        *,
        runtime: RuntimeSettings,
    ) -> list[ExternalSource]:
        """返回当前到期的启用源（原始行，供 dispatcher）。不记录密码。

        事务边界：调用方持有 session；只查询。
        副作用：无。
        """
        now = get_clock().now()
        rows = await self._repo.list_enabled(session)
        return [row for row in rows if self.is_due(row, runtime=runtime, now=now)]

    async def record_success(
        self,
        session: AsyncSession,
        *,
        source_id: int,
        error: str | None = None,
    ) -> None:
        """记录一次成功同步。enabled 不变；error 参数忽略，last_error 清零。

        事务边界：调用方持有 session；只 flush，不 commit。
        副作用：更新 last_sync_at / last_success_at / last_error /
        consecutive_failures。FOR UPDATE 锁定该行。
        """
        del error
        source = await self._require_live_for_update(session, source_id)
        now = get_clock().now()
        source.last_sync_at = now
        source.last_success_at = now
        source.last_error = None
        source.consecutive_failures = 0
        await session.flush()

    async def record_failure(
        self,
        session: AsyncSession,
        *,
        source_id: int,
        error: str,
        runtime: RuntimeSettings,
    ) -> ExternalSourceView:
        """记录一次失败。达 max_failures 后停用源。

        事务边界：调用方持有 session；只 flush，不 commit。
        副作用：更新 last_sync_at / last_error / consecutive_failures；
        可能把 enabled 置 False。错误文本截断并去掉疑似口令片段。
        """
        source = await self._require_live_for_update(session, source_id)
        source.last_sync_at = get_clock().now()
        source.last_error = _sanitize_error(error)
        source.consecutive_failures += 1
        if source.consecutive_failures >= _max_failures(runtime):
            was_enabled = source.enabled
            source.enabled = False
            if was_enabled:
                log.warning(
                    "meridian.sync.source_disabled",
                    source_id=source.id,
                    failures=source.consecutive_failures,
                )
        await session.flush()
        return to_view(source, max_failures=_max_failures(runtime))

    async def reconcile_collections(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        source_id: int,
        remotes: Sequence[RemoteCollectionHint],
        runtime: RuntimeSettings,
    ) -> list[ExternalCollectionView]:
        """按远端发现结果补齐本地映射。不自动删除消失的远端集合。

        事务边界：调用方持有 session；只 flush，不 commit。
        副作用：为尚未存在的 remote_href 插入 ExternalCollection，并经
        CollectionService.create_with_slug 创建 source_type=external 的本地日历
        （slug 为 ``external-{source_id}-{n}``，n 从 1 递增，遇 ConflictError 重试）。
        已有映射更新 display_name；远端新声明的组件只并入本地
        supported_components，不收缩。不重置 enabled。
        远端消失的集合留给后续引擎处理，本方法不删除。
        """
        source = await self._require_owned_for_update(session, user_id, source_id)
        existing = await self._repo.list_collections(session, source.id)
        by_href = {row.remote_href: row for row in existing}
        seen: set[str] = set()
        next_n = 1
        for hint in remotes:
            href = hint.href.strip()
            if not href or href in seen:
                continue
            seen.add(href)
            current = by_href.get(href)
            if current is None:
                next_n = await self._insert_mapped_collection(
                    session,
                    source=source,
                    hint=hint,
                    href=href,
                    runtime=runtime,
                    start_n=next_n,
                )
                continue
            if hint.display_name is not None and hint.display_name != current.remote_display_name:
                current.remote_display_name = hint.display_name
            if hint.components and current.local_collection_id is not None:
                local = await self._collections.get(session, current.local_collection_id)
                extra = [item for item in hint.components if item not in local.supported_components]
                if extra:
                    local.supported_components = [*local.supported_components, *extra]
        await session.flush()
        rows = await self._repo.list_collections(session, source.id)
        return [to_collection_view(row) for row in rows]

    async def _insert_mapped_collection(
        self,
        session: AsyncSession,
        *,
        source: ExternalSource,
        hint: RemoteCollectionHint,
        href: str,
        runtime: RuntimeSettings,
        start_n: int,
    ) -> int:
        components = list(hint.components) or ["VEVENT", "VTODO"]
        local, used_n = await self._create_local_calendar(
            session,
            user_id=source.user_id,
            source_id=source.id,
            display_name=hint.display_name,
            components=components,
            runtime=runtime,
            start_n=start_n,
        )
        token = hint.sync_token if hint.supports_sync_collection else None
        try:
            await self._repo.add_collection(
                session,
                ExternalCollection(
                    source_id=source.id,
                    remote_href=href,
                    remote_display_name=hint.display_name,
                    remote_sync_token=token,
                    remote_ctag=hint.ctag,
                    local_collection_id=local.id,
                    enabled=True,
                ),
            )
        except IntegrityError as exc:
            raise ConflictError("外部集合已存在", remote_href=href) from exc
        return used_n + 1

    async def _create_local_calendar(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        source_id: int,
        display_name: str | None,
        components: list[str],
        runtime: RuntimeSettings,
        start_n: int,
    ) -> tuple[DavCollection, int]:
        n = max(start_n, 1)
        for _ in range(_MAX_SLUG_ATTEMPTS):
            slug = f"external-{source_id}-{n}"
            name = display_name.strip() if display_name and display_name.strip() else slug
            try:
                local = await self._collections.create_with_slug(
                    session,
                    user_id=user_id,
                    collection_type=CollectionType.CALENDAR,
                    slug=slug,
                    name=name,
                    supported_components=components,
                    source_type=SourceType.EXTERNAL,
                    runtime=runtime,
                )
            except ConflictError:
                n += 1
                continue
            return local, n
        raise InvalidPayloadError("无法分配外部集合 slug", source_id=source_id)

    async def _require_owned(
        self, session: AsyncSession, user_id: int, source_id: int
    ) -> ExternalSource:
        source = await self._repo.get(session, source_id)
        if (
            source is None
            or source.deleted_at is not None
            or source.user_id != user_id
            or source.kind == ExternalKind.ICS
        ):
            raise NotFoundError("外部源不存在", source_id=source_id)
        return source

    async def _require_owned_for_update(
        self, session: AsyncSession, user_id: int, source_id: int
    ) -> ExternalSource:
        source = await self._repo.get_for_update(session, source_id)
        if (
            source is None
            or source.deleted_at is not None
            or source.user_id != user_id
            or source.kind == ExternalKind.ICS
        ):
            raise NotFoundError("外部源不存在", source_id=source_id)
        return source

    async def _require_ics_for_update(
        self, session: AsyncSession, user_id: int, source_id: int
    ) -> ExternalSource:
        source = await self._repo.get_for_update(session, source_id)
        if (
            source is None
            or source.deleted_at is not None
            or source.user_id != user_id
            or source.kind != ExternalKind.ICS
        ):
            raise NotFoundError("ICS 订阅不存在", source_id=source_id)
        return source

    async def _require_live_for_update(
        self, session: AsyncSession, source_id: int
    ) -> ExternalSource:
        source = await self._repo.get_for_update(session, source_id)
        if source is None or source.deleted_at is not None:
            raise NotFoundError("外部源不存在", source_id=source_id)
        return source


def _parse_kind(kind: str) -> str:
    raw = kind.strip()
    try:
        parsed = ExternalKind(raw.casefold())
    except ValueError:
        raise InvalidPayloadError("非法外部源类型", kind=kind) from None
    if parsed != ExternalKind.CALDAV:
        raise InvalidPayloadError("暂只支持 CalDAV 外部源", kind=kind)
    return parsed.value


def _validate_interval(value: int) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 1 or value > 2_147_483_647:
        raise InvalidPayloadError("同步间隔必须为正整数", sync_interval_seconds=value)
    return value


def _validate_conflict_policy(value: str) -> str:
    if value not in {"skip", "overwrite", "duplicate"}:
        raise InvalidPayloadError("非法 UID 冲突策略", on_conflict=value)
    return value


def _decrypt_ics_url(source: ExternalSource, *, app_secret: str) -> str:
    if source.encrypted_url is None:
        raise InvalidPayloadError("ICS 订阅地址密文缺失", source_id=source.id)
    return decrypt_secret(source.encrypted_url, app_secret=app_secret)


def _to_ics_view(
    source: ExternalSource,
    *,
    url: str,
    max_failures: int,
) -> IcsSubscriptionView:
    if source.target_collection_id is None:
        raise InvalidPayloadError("ICS 订阅目标日历缺失", source_id=source.id)
    return IcsSubscriptionView(
        id=source.id,
        name=source.name,
        url=redact_ics_url(url),
        collection_id=source.target_collection_id,
        sync_interval_seconds=source.sync_interval_seconds,
        enabled=source.enabled,
        last_sync_at=source.last_sync_at,
        last_success_at=source.last_success_at,
        last_error=source.last_error,
        consecutive_failures=source.consecutive_failures,
        stopped=source.consecutive_failures >= max_failures,
    )


def _normalize_username(username: str | None) -> str | None:
    if username is None:
        return None
    stripped = username.strip()
    return stripped or None


def _encrypt_optional(password: str | None, *, app_secret: str) -> bytes | None:
    if password is None or password == "":
        return None
    return encrypt_secret(password, app_secret=app_secret)


def _max_failures(runtime: RuntimeSettings) -> int:
    return runtime.sync.max_failures


def _backoff_max_seconds(runtime: RuntimeSettings) -> int:
    backoff_max = getattr(runtime.sync, "backoff_max_seconds", _DEFAULT_BACKOFF_MAX)
    if not isinstance(backoff_max, int) or isinstance(backoff_max, bool):
        return _DEFAULT_BACKOFF_MAX
    return backoff_max


def _sanitize_error(message: str) -> str:
    redacted = _URL_RE.sub("[订阅地址已隐藏]", message)
    redacted = _USERINFO_RE.sub(r"\1:***@", redacted)
    redacted = _SECRET_QUERY_RE.sub(r"\1***", redacted)
    stripped = redacted.strip()
    if len(stripped) <= _MAX_ERROR_LEN:
        return stripped
    return stripped[:_MAX_ERROR_LEN]
