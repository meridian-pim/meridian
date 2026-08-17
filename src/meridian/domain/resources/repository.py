"""资源仓储。"""

from __future__ import annotations

from typing import cast

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.db.models.resource import DavResource


class ResourceRepository:
    async def get_by_href(
        self, session: AsyncSession, collection_id: int, href: str
    ) -> DavResource | None:
        stmt = select(DavResource).where(
            DavResource.collection_id == collection_id, DavResource.href == href
        )
        return cast(DavResource | None, await session.scalar(stmt))

    async def get_by_href_for_update(
        self, session: AsyncSession, collection_id: int, href: str
    ) -> DavResource | None:
        stmt = (
            select(DavResource)
            .where(DavResource.collection_id == collection_id, DavResource.href == href)
            .with_for_update()
        )
        return cast(DavResource | None, await session.scalar(stmt))

    async def get_for_update(self, session: AsyncSession, resource_id: int) -> DavResource | None:
        stmt = select(DavResource).where(DavResource.id == resource_id).with_for_update()
        return cast(DavResource | None, await session.scalar(stmt))

    async def get_live_by_uid(
        self, session: AsyncSession, collection_id: int, uid: str
    ) -> DavResource | None:
        stmt = select(DavResource).where(
            DavResource.collection_id == collection_id,
            DavResource.uid == uid,
            DavResource.deleted_at.is_(None),
        )
        return cast(DavResource | None, await session.scalar(stmt))

    async def list_live(
        self, session: AsyncSession, collection_id: int | None = None
    ) -> list[DavResource]:
        stmt = select(DavResource).where(DavResource.deleted_at.is_(None))
        if collection_id is not None:
            stmt = stmt.where(DavResource.collection_id == collection_id)
        stmt = stmt.order_by(DavResource.id)
        return list((await session.scalars(stmt)).all())

    async def add(self, session: AsyncSession, resource: DavResource) -> DavResource:
        session.add(resource)
        await session.flush()
        return resource
