"""每日清理：同步日志、tombstone、可选历史版本。

事务边界：调用方持有 session；本任务只 flush，不 commit。
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.config import Settings
from meridian.core.logging import get_logger
from meridian.domain.maintenance.service import CleanupService

log = get_logger(__name__)


async def run_cleanup(session: AsyncSession, settings: Settings) -> None:
    stats = await CleanupService().purge(
        session,
        journal_days=settings.sync_journal_retention_days,
        tombstone_days=settings.tombstone_retention_days,
        version_retention_count=settings.version_retention_count,
    )
    log.info(
        "meridian.jobs.cleanup.done",
        journal_deleted=stats.journal_deleted,
        collections_raised=stats.collections_raised,
        tombstones_deleted=stats.tombstones_deleted,
        versions_trimmed=stats.versions_trimmed,
    )
