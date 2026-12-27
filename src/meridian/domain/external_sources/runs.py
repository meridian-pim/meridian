"""外部源同步运行历史：写入、分页、保留裁剪。

事务边界：调用方持有 session。写方法只 flush，不 commit。
副作用：无（不写 audit_log、不推 sync_seq）。
"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import Clock, get_clock
from meridian.core.errors import InvalidPayloadError, NotFoundError
from meridian.db.models.external import ExternalSource, ExternalSyncRun
from meridian.db.types import SyncRunOutcome

_OUTCOMES = frozenset(item.value for item in SyncRunOutcome)


class ExternalSyncRunService:
    def __init__(self, clock: Clock | None = None) -> None:
        self._clock = clock or get_clock()

    async def record(
        self,
        session: AsyncSession,
        *,
        source_id: int,
        started_at: datetime,
        finished_at: datetime | None = None,
        outcome: str,
        created_count: int = 0,
        updated_count: int = 0,
        deleted_count: int = 0,
        error: str | None = None,
    ) -> ExternalSyncRun:
        """追加一条同步运行记录。只 flush。

        ``outcome`` 必须是 success / failure / incomplete。失败时 ``error`` 会截断
        并去掉疑似口令片段，与 ``ExternalSource.last_error`` 同一套清洗。
        """
        if outcome not in _OUTCOMES:
            raise InvalidPayloadError("非法同步结果", outcome=outcome)
        from meridian.domain.external_sources.service import _sanitize_error

        row = ExternalSyncRun(
            source_id=source_id,
            started_at=started_at,
            finished_at=finished_at if finished_at is not None else self._clock.now(),
            outcome=outcome,
            created_count=created_count,
            updated_count=updated_count,
            deleted_count=deleted_count,
            error=None if error is None else _sanitize_error(error),
        )
        session.add(row)
        await session.flush()
        return row

    async def list_page(
        self,
        session: AsyncSession,
        *,
        before: tuple[datetime, int] | None = None,
        limit: int = 50,
        user_id: int | None = None,
        source_id: int | None = None,
        outcome: str | None = None,
    ) -> list[ExternalSyncRun]:
        """同步运行，新的在前。``before`` 为上一页最后一项 ``(started_at, id)``（不含）。只查询。

        ``user_id`` 指定时只查本人的源，省略时供实例运维查询。
        ``source_id`` 给出时，源必须存在（含已软删）；不存在或不归本人则 not_found。
        """
        if source_id is not None:
            source = await session.get(ExternalSource, source_id)
            if source is None or (user_id is not None and source.user_id != user_id):
                raise NotFoundError("外部源不存在", source_id=source_id)
        if outcome is not None and outcome not in _OUTCOMES:
            raise InvalidPayloadError("非法同步结果", outcome=outcome)
        stmt = (
            select(ExternalSyncRun)
            .order_by(ExternalSyncRun.started_at.desc(), ExternalSyncRun.id.desc())
            .limit(limit)
        )
        if user_id is not None:
            stmt = stmt.join(ExternalSource).where(ExternalSource.user_id == user_id)
        if source_id is not None:
            stmt = stmt.where(ExternalSyncRun.source_id == source_id)
        if outcome is not None:
            stmt = stmt.where(ExternalSyncRun.outcome == outcome)
        if before is not None:
            started_at, row_id = before
            stmt = stmt.where(
                or_(
                    ExternalSyncRun.started_at < started_at,
                    and_(
                        ExternalSyncRun.started_at == started_at,
                        ExternalSyncRun.id < row_id,
                    ),
                )
            )
        return list((await session.scalars(stmt)).all())

    async def purge_older_than(self, session: AsyncSession, cutoff: datetime) -> int:
        """删除 ``started_at`` 早于 cutoff 的行。只 flush。"""
        to_delete = await session.scalar(
            select(func.count())
            .select_from(ExternalSyncRun)
            .where(ExternalSyncRun.started_at < cutoff)
        )
        await session.execute(delete(ExternalSyncRun).where(ExternalSyncRun.started_at < cutoff))
        return int(to_delete or 0)

    async def purge_beyond_days(
        self, session: AsyncSession, *, days: int, now: datetime | None = None
    ) -> int:
        """按保留天数删除。``days`` 为 0 时截止点就是 ``now``。"""
        instant = now if now is not None else self._clock.now()
        return await self.purge_older_than(session, instant - timedelta(days=days))
