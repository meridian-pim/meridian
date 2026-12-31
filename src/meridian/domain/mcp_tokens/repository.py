"""mcp_tokens 仓储。"""

from __future__ import annotations

from datetime import datetime
from typing import cast

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.db.models.mcp_token import McpToken


class McpTokenRepository:
    async def get(self, session: AsyncSession, token_id: int) -> McpToken | None:
        return await session.get(McpToken, token_id)

    async def get_active(
        self, session: AsyncSession, token_id: int, *, now: datetime
    ) -> McpToken | None:
        stmt = select(McpToken).where(
            McpToken.id == token_id,
            McpToken.revoked_at.is_(None),
            or_(McpToken.expires_at.is_(None), McpToken.expires_at > now),
        )
        return cast(
            McpToken | None, await session.scalar(stmt.execution_options(populate_existing=True))
        )

    async def list_for_user(self, session: AsyncSession, user_id: int) -> list[McpToken]:
        stmt = select(McpToken).where(McpToken.user_id == user_id).order_by(McpToken.id.desc())
        return list((await session.scalars(stmt)).all())

    async def add(self, session: AsyncSession, row: McpToken) -> McpToken:
        session.add(row)
        await session.flush()
        return row
