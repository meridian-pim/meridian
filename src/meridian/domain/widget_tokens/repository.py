"""widget_tokens 仓储。"""

from __future__ import annotations

from datetime import datetime
from typing import cast

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.db.models.widget_token import WidgetToken


class WidgetTokenRepository:
    async def get(self, session: AsyncSession, token_id: int) -> WidgetToken | None:
        return await session.get(WidgetToken, token_id)

    async def get_active(
        self, session: AsyncSession, token_id: int, *, now: datetime
    ) -> WidgetToken | None:
        stmt = select(WidgetToken).where(
            WidgetToken.id == token_id,
            WidgetToken.revoked_at.is_(None),
            or_(WidgetToken.expires_at.is_(None), WidgetToken.expires_at > now),
        )
        return cast(
            WidgetToken | None, await session.scalar(stmt.execution_options(populate_existing=True))
        )

    async def list_for_user(self, session: AsyncSession, user_id: int) -> list[WidgetToken]:
        stmt = (
            select(WidgetToken)
            .where(WidgetToken.user_id == user_id)
            .order_by(WidgetToken.id.desc())
        )
        return list((await session.scalars(stmt)).all())

    async def add(self, session: AsyncSession, row: WidgetToken) -> WidgetToken:
        session.add(row)
        await session.flush()
        return row
