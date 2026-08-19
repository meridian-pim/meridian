"""写入 / 查询 / 清理 dav_client_stats。

事务边界：调用方持有 session。写方法只 flush，不 commit。
副作用：无（不写 audit_log、不推 sync_seq）。
"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import Clock, get_clock
from meridian.db.models.dav_client_stats import DavClientStats

# User-Agent 是攻击者可控的无界字符串：截断长度，并限制不同 UA 行数。
MAX_UA_LENGTH = 256
MAX_CARDINALITY = 512
OVERFLOW_UA = "[other]"


def normalize_user_agent(raw: str | None) -> str:
    """截断 UA；缺省为 ``""``。不加截断标记，避免超长前缀再分叉。"""
    if raw is None:
        return ""
    if len(raw) <= MAX_UA_LENGTH:
        return raw
    return raw[:MAX_UA_LENGTH]


class DavClientStatsService:
    def __init__(self, clock: Clock | None = None) -> None:
        self._clock = clock or get_clock()

    async def apply_hits(
        self,
        session: AsyncSession,
        hits: dict[str, tuple[int, datetime]],
    ) -> None:
        """把一批 ``(count, last_seen)`` 累加进表，并执行基数上限。只 flush。"""
        if not hits:
            return
        rows = [
            {
                "user_agent": normalize_user_agent(user_agent),
                "request_count": max(0, int(count)),
                "last_seen_at": seen,
            }
            for user_agent, (count, seen) in hits.items()
            if int(count) > 0
        ]
        if not rows:
            return
        stmt = insert(DavClientStats).values(rows)
        stmt = stmt.on_conflict_do_update(
            index_elements=["user_agent"],
            set_={
                "request_count": DavClientStats.request_count + stmt.excluded.request_count,
                "last_seen_at": func.greatest(
                    DavClientStats.last_seen_at, stmt.excluded.last_seen_at
                ),
            },
        )
        await session.execute(stmt)
        await self._enforce_cardinality(session)
        await session.flush()

    async def list_page(
        self,
        session: AsyncSession,
        *,
        before: tuple[datetime, str] | None = None,
        limit: int = 50,
    ) -> list[DavClientStats]:
        """最近活跃的在前。``before`` 为上一页最后一项 ``(last_seen_at, user_agent)``（不含）。只查询。"""
        stmt = (
            select(DavClientStats)
            .order_by(DavClientStats.last_seen_at.desc(), DavClientStats.user_agent.desc())
            .limit(limit)
        )
        if before is not None:
            last_seen_at, user_agent = before
            stmt = stmt.where(
                or_(
                    DavClientStats.last_seen_at < last_seen_at,
                    and_(
                        DavClientStats.last_seen_at == last_seen_at,
                        DavClientStats.user_agent < user_agent,
                    ),
                )
            )
        return list((await session.scalars(stmt)).all())

    async def purge_older_than(self, session: AsyncSession, cutoff: datetime) -> int:
        """删除 ``last_seen_at`` 早于 cutoff 的行。只 flush。"""
        to_delete = await session.scalar(
            select(func.count())
            .select_from(DavClientStats)
            .where(DavClientStats.last_seen_at < cutoff)
        )
        await session.execute(delete(DavClientStats).where(DavClientStats.last_seen_at < cutoff))
        return int(to_delete or 0)

    async def purge_beyond_days(
        self, session: AsyncSession, *, days: int, now: datetime | None = None
    ) -> int:
        """按保留天数删除。``days`` 为 0 时截止点就是 ``now``。"""
        instant = now if now is not None else self._clock.now()
        return await self.purge_older_than(session, instant - timedelta(days=days))

    async def _enforce_cardinality(self, session: AsyncSession) -> None:
        """超过上限时保留最近活跃的 ``MAX-1`` 行真实 UA，其余并入 overflow。"""
        total = int(await session.scalar(select(func.count()).select_from(DavClientStats)) or 0)
        if total <= MAX_CARDINALITY:
            return
        real_count = int(
            await session.scalar(
                select(func.count())
                .select_from(DavClientStats)
                .where(DavClientStats.user_agent != OVERFLOW_UA)
            )
            or 0
        )
        doomed_n = real_count - (MAX_CARDINALITY - 1)
        if doomed_n <= 0:
            return
        doomed = list(
            (
                await session.scalars(
                    select(DavClientStats)
                    .where(DavClientStats.user_agent != OVERFLOW_UA)
                    .order_by(
                        DavClientStats.last_seen_at.asc(),
                        DavClientStats.user_agent.asc(),
                    )
                    .limit(doomed_n)
                )
            ).all()
        )
        if not doomed:
            return
        overflow_count = sum(int(row.request_count) for row in doomed)
        overflow_seen = max(row.last_seen_at for row in doomed)
        overflow_stmt = insert(DavClientStats).values(
            user_agent=OVERFLOW_UA,
            request_count=overflow_count,
            last_seen_at=overflow_seen,
        )
        overflow_stmt = overflow_stmt.on_conflict_do_update(
            index_elements=["user_agent"],
            set_={
                "request_count": (
                    DavClientStats.request_count + overflow_stmt.excluded.request_count
                ),
                "last_seen_at": func.greatest(
                    DavClientStats.last_seen_at, overflow_stmt.excluded.last_seen_at
                ),
            },
        )
        await session.execute(overflow_stmt)
        await session.execute(
            delete(DavClientStats).where(
                DavClientStats.user_agent.in_([row.user_agent for row in doomed])
            )
        )
