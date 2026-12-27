"""写入 / 查询 / 清理 error_log。

事务边界：调用方持有 session。写方法只 flush，不 commit。
副作用：无（不写 audit_log、不推 sync_seq）。
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import Clock, get_clock
from meridian.db.models.error_log import ErrorLog


def _like_contains(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


class ErrorLogService:
    def __init__(self, clock: Clock | None = None) -> None:
        self._clock = clock or get_clock()

    async def record(
        self,
        session: AsyncSession,
        *,
        level: str,
        logger_name: str = "",
        event: str = "",
        message: str = "",
        source: str,
        plugin_id: str | None = None,
        request_id: str | None = None,
        job_name: str | None = None,
        run_id: int | None = None,
        fields: dict[str, Any] | None = None,
        created_at: datetime | None = None,
    ) -> ErrorLog:
        """追加一条错误日志。只 flush。"""
        row = ErrorLog(
            level=level.upper(),
            logger_name=logger_name,
            event=event,
            message=message,
            source=source,
            plugin_id=plugin_id,
            request_id=request_id,
            job_name=job_name,
            run_id=run_id,
            fields=fields or {},
            created_at=created_at if created_at is not None else self._clock.now(),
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
        level: str | None = None,
        source: str | None = None,
        plugin_id: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        q: str | None = None,
    ) -> list[ErrorLog]:
        """错误日志，新的在前。``before`` 为上一页最后一项 ``(created_at, id)``（不含）。只查询。"""
        stmt = (
            select(ErrorLog)
            # 同步故障可能包含个人远端地址、正文或异常堆栈。管理员只读运行摘要。
            # 在分页、关键词匹配前排除这些记录，兼容 worker 写入的 job 字段。
            .where(
                ErrorLog.job_name.is_distinct_from("external_sync"),
                ErrorLog.fields["job"].astext.is_distinct_from("external_sync"),
                ~ErrorLog.event.startswith("meridian.sync."),
            )
            .order_by(ErrorLog.created_at.desc(), ErrorLog.id.desc())
            .limit(limit)
        )
        if level is not None:
            stmt = stmt.where(ErrorLog.level == level.strip().upper())
        if source is not None:
            stmt = stmt.where(ErrorLog.source == source)
        if plugin_id is not None:
            stmt = stmt.where(ErrorLog.plugin_id == plugin_id)
        if since is not None:
            stmt = stmt.where(ErrorLog.created_at >= since)
        if until is not None:
            stmt = stmt.where(ErrorLog.created_at < until)
        if q:
            pattern = _like_contains(q.strip())
            stmt = stmt.where(
                or_(
                    ErrorLog.event.ilike(pattern, escape="\\"),
                    ErrorLog.message.ilike(pattern, escape="\\"),
                )
            )
        if before is not None:
            created_at, row_id = before
            stmt = stmt.where(
                or_(
                    ErrorLog.created_at < created_at,
                    and_(ErrorLog.created_at == created_at, ErrorLog.id < row_id),
                )
            )
        return list((await session.scalars(stmt)).all())

    async def purge_older_than(self, session: AsyncSession, cutoff: datetime) -> int:
        """删除 ``created_at`` 早于 cutoff 的行。只 flush。"""
        to_delete = await session.scalar(
            select(func.count()).select_from(ErrorLog).where(ErrorLog.created_at < cutoff)
        )
        await session.execute(delete(ErrorLog).where(ErrorLog.created_at < cutoff))
        return int(to_delete or 0)

    async def purge_beyond_days(
        self, session: AsyncSession, *, days: int, now: datetime | None = None
    ) -> int:
        """按保留天数删除。``days`` 为 0 时截止点就是 ``now``。"""
        instant = now if now is not None else self._clock.now()
        return await self.purge_older_than(session, instant - timedelta(days=days))
