"""CATEGORIES ⇄ tags 同步。

事务边界：由调用方（ResourceService）持有 session，本服务只 flush。
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from meridian.db.models.tag import Tag
from meridian.domain.tags.repository import TagRepository
from meridian.domain.tags.schemas import parse_categories


class TagService:
    def __init__(self) -> None:
        self._repo = TagRepository()

    async def sync_categories(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        resource_id: int,
        categories: list[str],
    ) -> None:
        refs = parse_categories(categories)
        tag_ids: list[int] = []
        for ref in refs:
            tag = await self._repo.get_by_name(session, user_id, ref.name)
            if tag is None:
                tag = await self._repo.add(
                    session,
                    Tag(user_id=user_id, name=ref.name, display_name=ref.display_name),
                )
            tag_ids.append(tag.id)
        await self._repo.replace_resource_tags(session, resource_id, tag_ids)
