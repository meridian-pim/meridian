"""写入 / 查询 audit_log。

事务边界：调用方持有 session。写方法只 flush，不 commit。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import Clock, get_clock
from meridian.db.models.audit import AuditLog
from meridian.db.types import ActorType


class AuditService:
    def __init__(self, clock: Clock | None = None) -> None:
        self._clock = clock or get_clock()

    async def record(
        self,
        session: AsyncSession,
        *,
        action: str,
        actor_type: str = ActorType.USER,
        user_id: int | None = None,
        source: str | None = None,
        target_type: str | None = None,
        target_id: int | None = None,
        ip: str | None = None,
        user_agent: str | None = None,
        detail: dict[str, Any] | None = None,
    ) -> AuditLog:
        """追加一条审计记录。只 flush。"""
        row = AuditLog(
            user_id=user_id,
            actor_type=actor_type,
            action=action,
            target_type=target_type,
            target_id=target_id,
            source=source,
            ip=ip,
            user_agent=user_agent,
            detail=detail or {},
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
        action: str | None = None,
        user_id: int | None = None,
        actor_type: str | None = None,
        source: str | None = None,
        target_type: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
    ) -> list[AuditLog]:
        """审计记录，新的在前。``before`` 为上一页最后一项 ``(created_at, id)``（不含）。只查询。"""
        stmt = (
            select(AuditLog).order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(limit)
        )
        if action is not None:
            stmt = stmt.where(AuditLog.action == action)
        if user_id is not None:
            stmt = stmt.where(AuditLog.user_id == user_id)
        if actor_type is not None:
            stmt = stmt.where(AuditLog.actor_type == actor_type)
        if source is not None:
            stmt = stmt.where(AuditLog.source == source)
        if target_type is not None:
            stmt = stmt.where(AuditLog.target_type == target_type)
        if since is not None:
            stmt = stmt.where(AuditLog.created_at >= since)
        if until is not None:
            stmt = stmt.where(AuditLog.created_at < until)
        if before is not None:
            created_at, row_id = before
            stmt = stmt.where(
                or_(
                    AuditLog.created_at < created_at,
                    and_(AuditLog.created_at == created_at, AuditLog.id < row_id),
                )
            )
        return list((await session.scalars(stmt)).all())
