"""CATEGORIES ⇄ tags 同步。

事务边界：由调用方（ResourceService）持有 session，本服务只 flush。
"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from meridian.db.models.tag import Tag
from meridian.domain.tags.repository import TagRepository
from meridian.domain.tags.schemas import parse_categories


class TagService:
    def __init__(self) -> None:
        self._repo = TagRepository()
        self._by_name: dict[tuple[int, str], Tag] = {}

    async def sync_categories(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        resource_id: int,
        categories: list[str],
        clear: bool = True,
    ) -> None:
        refs = parse_categories(categories)
        tag_ids: list[int] = []
        for ref in refs:
            key = (user_id, ref.name)
            tag = self._by_name.get(key)
            if tag is None:
                tag = await self._repo.get_by_name(session, user_id, ref.name)
                if tag is None:
                    tag = await self._repo.add(
                        session,
                        Tag(user_id=user_id, name=ref.name, display_name=ref.display_name),
                    )
                self._by_name[key] = tag
            tag_ids.append(tag.id)
        await self._repo.replace_resource_tags(session, resource_id, tag_ids, clear=clear)

    async def list_for_resource(self, session: AsyncSession, resource_id: int) -> list[Tag]:
        """资源上的标签，按 name 排序。无副作用。"""
        return await self._repo.list_for_resource(session, resource_id)

    async def list_for_resources(
        self, session: AsyncSession, resource_ids: Sequence[int]
    ) -> dict[int, list[Tag]]:
        """批量读取资源标签，按 name 排序。无副作用。"""
        return await self._repo.list_for_resources(session, resource_ids)
