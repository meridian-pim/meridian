"""保留策略清理：同步日志、tombstone 硬删除、可选版本裁剪。

事务边界：调用方持有 session；本服务只 flush，不 commit。
副作用：抬高 ``dav_collections.min_valid_seq``、物理删除超期 tombstone
（``resource_versions`` 有 ON DELETE CASCADE）、按 ``version_retention_count``
丢掉更旧的历史版本、按 ``dav.debug_log_retention_days`` 删除 DAV 调试日志、
按 ``dav.client_stats_retention_days`` 删除 DAV 客户端访问聚合、
按 ``sync.run_history_retention_days`` 删除外部同步运行历史、
按 ``retention.error_log_days`` 删除进程错误日志。
不写 collection_changes。
purge 末尾写一条 ``jobs.cleanup`` 审计（在删旧审计之后，以免同趟被清掉）。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import Clock, get_clock
from meridian.db.models.audit import AuditLog
from meridian.db.models.collection import DavCollection
from meridian.db.models.resource import DavResource
from meridian.db.models.sync import CollectionChange
from meridian.db.models.version import ResourceVersion
from meridian.db.types import ActorType
from meridian.domain.dav_clients.service import DavClientStatsService
from meridian.domain.dav_debug.service import DavRequestLogService
from meridian.domain.error_log.service import ErrorLogService


@dataclass(frozen=True)
class CleanupStats:
    journal_deleted: int
    collections_raised: int
    tombstones_deleted: int
    versions_trimmed: int
    audit_deleted: int
    dav_debug_log_deleted: int
    client_stats_deleted: int
    sync_run_history_deleted: int
    error_log_deleted: int


class CleanupService:
    def __init__(self, clock: Clock | None = None) -> None:
        self._clock = clock or get_clock()

    async def purge(
        self,
        session: AsyncSession,
        *,
        now: datetime | None = None,
        journal_days: int,
        tombstone_days: int,
        audit_log_days: int,
        version_retention_count: int = 0,
        dav_debug_log_days: int = 7,
        client_stats_days: int = 90,
        sync_run_history_days: int = 90,
        error_log_days: int = 90,
    ) -> CleanupStats:
        """按截止时刻清理过期同步日志、tombstone、审计日志、DAV 调试日志、
        DAV 客户端访问聚合、外部同步运行历史、进程错误日志与可选历史版本。

        ``journal_days`` / ``tombstone_days`` / ``audit_log_days`` /
        ``dav_debug_log_days`` / ``client_stats_days`` / ``sync_run_history_days`` /
        ``error_log_days`` 为 0 时截止点就是 ``now``，只会删时间戳 **早于** ``now`` 的行。
        """
        instant = now if now is not None else self._clock.now()
        journal_cutoff = instant - timedelta(days=journal_days)
        tombstone_cutoff = instant - timedelta(days=tombstone_days)

        collections_raised, journal_deleted = await self._purge_journal(session, journal_cutoff)
        tombstones_deleted = await self._purge_tombstones(session, tombstone_cutoff)
        versions_trimmed = 0
        if version_retention_count > 0:
            versions_trimmed = await self._trim_versions(session, version_retention_count)
        audit_cutoff = instant - timedelta(days=audit_log_days)
        audit_deleted = await self._purge_audit_logs(session, audit_cutoff)
        dav_debug_log_deleted = await DavRequestLogService(self._clock).purge_beyond_days(
            session, days=dav_debug_log_days, now=instant
        )
        client_stats_deleted = await DavClientStatsService(self._clock).purge_beyond_days(
            session, days=client_stats_days, now=instant
        )
        from meridian.domain.external_sources.runs import ExternalSyncRunService

        sync_run_history_deleted = await ExternalSyncRunService(self._clock).purge_beyond_days(
            session, days=sync_run_history_days, now=instant
        )
        error_log_deleted = await ErrorLogService(self._clock).purge_beyond_days(
            session, days=error_log_days, now=instant
        )

        session.add(
            AuditLog(
                user_id=None,
                actor_type=ActorType.SYSTEM,
                action="jobs.cleanup",
                target_type="maintenance",
                source="job",
                detail={
                    "journal_deleted": int(journal_deleted),
                    "collections_raised": int(collections_raised),
                    "tombstones_deleted": int(tombstones_deleted),
                    "versions_trimmed": int(versions_trimmed),
                    "audit_deleted": int(audit_deleted),
                    "dav_debug_log_deleted": int(dav_debug_log_deleted),
                    "client_stats_deleted": int(client_stats_deleted),
                    "sync_run_history_deleted": int(sync_run_history_deleted),
                    "error_log_deleted": int(error_log_deleted),
                },
                created_at=instant,
            )
        )
        session.expire_all()
        return CleanupStats(
            journal_deleted=journal_deleted,
            collections_raised=collections_raised,
            tombstones_deleted=tombstones_deleted,
            versions_trimmed=versions_trimmed,
            audit_deleted=audit_deleted,
            dav_debug_log_deleted=dav_debug_log_deleted,
            client_stats_deleted=client_stats_deleted,
            sync_run_history_deleted=sync_run_history_deleted,
            error_log_deleted=error_log_deleted,
        )

    async def _purge_journal(self, session: AsyncSession, cutoff: datetime) -> tuple[int, int]:
        """先按集合抬高 ``min_valid_seq``，再删过期 ``collection_changes``。"""
        aggregated = (
            select(
                CollectionChange.collection_id,
                func.max(CollectionChange.seq),
            )
            .where(CollectionChange.changed_at < cutoff)
            .group_by(CollectionChange.collection_id)
        )
        rows = (await session.execute(aggregated)).all()
        raised = 0
        for collection_id, max_seq in rows:
            if max_seq is None:
                continue
            await session.execute(
                update(DavCollection)
                .where(DavCollection.id == collection_id)
                .values(
                    min_valid_seq=func.greatest(DavCollection.min_valid_seq, max_seq),
                )
            )
            raised += 1

        to_delete = await session.scalar(
            select(func.count())
            .select_from(CollectionChange)
            .where(CollectionChange.changed_at < cutoff)
        )
        await session.execute(delete(CollectionChange).where(CollectionChange.changed_at < cutoff))
        return raised, int(to_delete or 0)

    async def _purge_tombstones(self, session: AsyncSession, cutoff: datetime) -> int:
        """硬删除超期 tombstone。href 唯一索引包含墓碑，这是有意的回收。"""
        doomed_stmt = select(DavResource.id).where(
            DavResource.deleted_at.is_not(None),
            DavResource.deleted_at < cutoff,
        )
        doomed_ids = list((await session.scalars(doomed_stmt)).all())
        if not doomed_ids:
            return 0

        # generated_from_id 没有 ON DELETE CASCADE，先断开指向即将删除行的引用。
        await session.execute(
            update(DavResource)
            .where(DavResource.generated_from_id.in_(doomed_ids))
            .values(generated_from_id=None)
        )
        await session.execute(delete(DavResource).where(DavResource.id.in_(doomed_ids)))
        return len(doomed_ids)

    async def _trim_versions(self, session: AsyncSession, keep: int) -> int:
        ranked = (
            select(
                ResourceVersion.id,
                func.row_number()
                .over(
                    partition_by=ResourceVersion.resource_id,
                    order_by=ResourceVersion.version_no.desc(),
                )
                .label("rn"),
            )
        ).subquery()
        stale_ids = list(
            (await session.scalars(select(ranked.c.id).where(ranked.c.rn > keep))).all()
        )
        if stale_ids:
            await session.execute(delete(ResourceVersion).where(ResourceVersion.id.in_(stale_ids)))
        return len(stale_ids)

    async def _purge_audit_logs(self, session: AsyncSession, cutoff: datetime) -> int:
        to_delete = await session.scalar(
            select(func.count()).select_from(AuditLog).where(AuditLog.created_at < cutoff)
        )
        await session.execute(delete(AuditLog).where(AuditLog.created_at < cutoff))
        return int(to_delete or 0)
