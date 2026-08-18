"""写入 audit_log。

事务边界：调用方持有 session。本服务只 flush，不 commit。
"""

from __future__ import annotations

from typing import Any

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
