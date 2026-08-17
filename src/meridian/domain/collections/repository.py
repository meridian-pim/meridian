"""集合仓储。"""

from __future__ import annotations

from typing import cast

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.db.models.collection import DavCollection


class CollectionRepository:
    async def get(self, session: AsyncSession, collection_id: int) -> DavCollection | None:
        return await session.get(DavCollection, collection_id)

    async def get_for_update(
        self, session: AsyncSession, collection_id: int
    ) -> DavCollection | None:
        stmt = select(DavCollection).where(DavCollection.id == collection_id).with_for_update()
        return cast(DavCollection | None, await session.scalar(stmt))

    async def get_by_slug(
        self,
        session: AsyncSession,
        user_id: int,
        collection_type: str,
        slug: str,
    ) -> DavCollection | None:
        stmt = select(DavCollection).where(
            DavCollection.user_id == user_id,
            DavCollection.type == collection_type,
            DavCollection.slug == slug,
            DavCollection.deleted_at.is_(None),
        )
        return cast(DavCollection | None, await session.scalar(stmt))

    async def list_for_user(self, session: AsyncSession, user_id: int) -> list[DavCollection]:
        stmt = (
            select(DavCollection)
            .where(DavCollection.user_id == user_id, DavCollection.deleted_at.is_(None))
            .order_by(DavCollection.display_order, DavCollection.id)
        )
        return list((await session.scalars(stmt)).all())

    async def add(self, session: AsyncSession, collection: DavCollection) -> DavCollection:
        session.add(collection)
        await session.flush()
        return collection
