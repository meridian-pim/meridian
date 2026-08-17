"""标签仓储。"""

from __future__ import annotations

from typing import cast

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.db.models.tag import ResourceTag, Tag


class TagRepository:
    async def get_by_name(self, session: AsyncSession, user_id: int, name: str) -> Tag | None:
        stmt = select(Tag).where(Tag.user_id == user_id, Tag.name == name)
        return cast(Tag | None, await session.scalar(stmt))

    async def add(self, session: AsyncSession, tag: Tag) -> Tag:
        session.add(tag)
        await session.flush()
        return tag

    async def replace_resource_tags(
        self, session: AsyncSession, resource_id: int, tag_ids: list[int]
    ) -> None:
        await session.execute(delete(ResourceTag).where(ResourceTag.resource_id == resource_id))
        for tag_id in tag_ids:
            session.add(ResourceTag(resource_id=resource_id, tag_id=tag_id))
        await session.flush()

    async def list_for_resource(self, session: AsyncSession, resource_id: int) -> list[Tag]:
        stmt = (
            select(Tag)
            .join(ResourceTag, ResourceTag.tag_id == Tag.id)
            .where(ResourceTag.resource_id == resource_id)
            .order_by(Tag.name)
        )
        return list((await session.scalars(stmt)).all())
