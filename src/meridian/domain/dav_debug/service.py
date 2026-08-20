"""写入 / 查询 / 清理 dav_request_log。

事务边界：调用方持有 session。写方法只 flush，不 commit。
副作用：无（不写 audit_log、不推 sync_seq）。
"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import Clock, get_clock
from meridian.db.models.dav_request_log import DavRequestLog

BODY_CAP_BYTES = 64 * 1024
TRUNCATION_MARKER = "\n[truncated]"
_USER_AGENT_CAP = 1024
_PATH_CAP = 2048


def decode_capped(raw: bytes, *, cap: int = BODY_CAP_BYTES) -> str:
    """把请求/响应体解码为文本，超过 ``cap`` 字节则截断并追加标记。"""
    truncated = len(raw) > cap
    text = raw[:cap].decode("utf-8", errors="replace")
    if truncated:
        return text + TRUNCATION_MARKER
    return text


def clip_text(value: str | None, *, cap: int) -> str | None:
    """截断非 body 的短文本字段；``None`` 保持 ``None``。"""
    if value is None:
        return None
    if len(value) <= cap:
        return value
    return value[:cap] + TRUNCATION_MARKER


class DavRequestLogService:
    def __init__(self, clock: Clock | None = None) -> None:
        self._clock = clock or get_clock()

    async def record(
        self,
        session: AsyncSession,
        *,
        user_id: int | None,
        method: str,
        path: str,
        depth: str | None,
        status_code: int,
        duration_ms: int,
        request_body: str,
        response_body: str,
        user_agent: str | None,
    ) -> DavRequestLog:
        """追加一条调试日志。只 flush。调用方必须已经截断 body、去掉凭证头。"""
        row = DavRequestLog(
            user_id=user_id,
            method=method,
            path=clip_text(path, cap=_PATH_CAP) or "",
            depth=depth,
            status_code=status_code,
            duration_ms=duration_ms,
            request_body=request_body,
            response_body=response_body,
            user_agent=clip_text(user_agent, cap=_USER_AGENT_CAP),
            created_at=self._clock.now(),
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
        method: str | None = None,
        status_code: int | None = None,
        path: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
    ) -> list[DavRequestLog]:
        """调试日志，新的在前。``before`` 为上一页最后一项 ``(created_at, id)``（不含）。只查询。"""
        stmt = (
            select(DavRequestLog)
            .order_by(DavRequestLog.created_at.desc(), DavRequestLog.id.desc())
            .limit(limit)
        )
        if user_id is not None:
            stmt = stmt.where(DavRequestLog.user_id == user_id)
        if method:
            stmt = stmt.where(func.upper(DavRequestLog.method) == method.strip().upper())
        if status_code is not None:
            stmt = stmt.where(DavRequestLog.status_code == status_code)
        if path:
            stmt = stmt.where(DavRequestLog.path.contains(path))
        if since is not None:
            stmt = stmt.where(DavRequestLog.created_at >= since)
        if until is not None:
            stmt = stmt.where(DavRequestLog.created_at < until)
        if before is not None:
            created_at, row_id = before
            stmt = stmt.where(
                or_(
                    DavRequestLog.created_at < created_at,
                    and_(DavRequestLog.created_at == created_at, DavRequestLog.id < row_id),
                )
            )
        return list((await session.scalars(stmt)).all())

    async def purge_older_than(self, session: AsyncSession, cutoff: datetime) -> int:
        """删除 ``created_at`` 早于 cutoff 的行。只 flush。"""
        to_delete = await session.scalar(
            select(func.count()).select_from(DavRequestLog).where(DavRequestLog.created_at < cutoff)
        )
        await session.execute(delete(DavRequestLog).where(DavRequestLog.created_at < cutoff))
        return int(to_delete or 0)

    async def purge_beyond_days(
        self, session: AsyncSession, *, days: int, now: datetime | None = None
    ) -> int:
        """按保留天数删除。``days`` 为 0 时截止点就是 ``now``。"""
        instant = now if now is not None else self._clock.now()
        return await self.purge_older_than(session, instant - timedelta(days=days))
