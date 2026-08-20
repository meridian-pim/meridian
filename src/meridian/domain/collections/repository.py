"""集合仓储。"""

from __future__ import annotations

from typing import cast

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.db.models.collection import DavCollection
from meridian.db.models.resource import DavResource
from meridian.db.models.user import User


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

    async def list_all_page(
        self,
        session: AsyncSession,
        *,
        before_id: int | None = None,
        limit: int = 50,
        user_id: int | None = None,
        collection_type: str | None = None,
        source_type: str | None = None,
        include_deleted: bool = False,
    ) -> list[tuple[DavCollection, str, int]]:
        """跨用户列出集合：一次 JOIN 用户名 + 活资源数 GROUP BY 子查询。"""
        counts = (
            select(DavResource.collection_id, func.count().label("n"))
            .where(DavResource.deleted_at.is_(None))
            .group_by(DavResource.collection_id)
            .subquery()
        )
        stmt = (
            select(DavCollection, User.username, func.coalesce(counts.c.n, 0))
            .join(User, User.id == DavCollection.user_id)
            .outerjoin(counts, counts.c.collection_id == DavCollection.id)
            .order_by(DavCollection.id.desc())
            .limit(limit)
        )
        if not include_deleted:
            stmt = stmt.where(DavCollection.deleted_at.is_(None))
        if user_id is not None:
            stmt = stmt.where(DavCollection.user_id == user_id)
        if collection_type is not None:
            stmt = stmt.where(DavCollection.type == collection_type)
        if source_type is not None:
            stmt = stmt.where(DavCollection.source_type == source_type)
        if before_id is not None:
            stmt = stmt.where(DavCollection.id < before_id)
        rows = (await session.execute(stmt)).all()
        return [(collection, str(username), int(count)) for collection, username, count in rows]

    async def get_overview(
        self, session: AsyncSession, collection_id: int
    ) -> tuple[DavCollection, str, int] | None:
        """单集一览：所有者用户名 + 活资源数。含已软删集合。"""
        counts = (
            select(DavResource.collection_id, func.count().label("n"))
            .where(DavResource.deleted_at.is_(None), DavResource.collection_id == collection_id)
            .group_by(DavResource.collection_id)
            .subquery()
        )
        stmt = (
            select(DavCollection, User.username, func.coalesce(counts.c.n, 0))
            .join(User, User.id == DavCollection.user_id)
            .outerjoin(counts, counts.c.collection_id == DavCollection.id)
            .where(DavCollection.id == collection_id)
        )
        row = (await session.execute(stmt)).first()
        if row is None:
            return None
        collection, username, count = row
        return collection, str(username), int(count)

    async def add(self, session: AsyncSession, collection: DavCollection) -> DavCollection:
        session.add(collection)
        await session.flush()
        return collection
