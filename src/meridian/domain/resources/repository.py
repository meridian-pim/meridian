"""资源仓储。"""

from __future__ import annotations

from datetime import datetime
from typing import cast

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.db.models.collection import DavCollection
from meridian.db.models.resource import DavResource


class ResourceRepository:
    async def get(self, session: AsyncSession, resource_id: int) -> DavResource | None:
        return cast(DavResource | None, await session.get(DavResource, resource_id))

    async def get_live_by_uid_for_user(
        self, session: AsyncSession, user_id: int, uid: str, *, include_deleted: bool = False
    ) -> list[DavResource]:
        stmt = (
            select(DavResource)
            .join(DavCollection, DavCollection.id == DavResource.collection_id)
            .where(
                DavCollection.user_id == user_id,
                DavCollection.deleted_at.is_(None),
                DavResource.uid == uid,
            )
        )
        if not include_deleted:
            stmt = stmt.where(DavResource.deleted_at.is_(None))
        stmt = stmt.order_by(DavResource.id)
        return list((await session.scalars(stmt)).all())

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

    async def get_by_external_href(
        self, session: AsyncSession, collection_id: int, external_href: str
    ) -> DavResource | None:
        stmt = select(DavResource).where(
            DavResource.collection_id == collection_id,
            DavResource.external_href == external_href,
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

    async def list_deleted_in_collection(
        self, session: AsyncSession, collection_id: int
    ) -> list[DavResource]:
        """集合内当前墓碑行，按 id 升序。只查询。"""
        stmt = (
            select(DavResource)
            .where(
                DavResource.collection_id == collection_id,
                DavResource.deleted_at.is_not(None),
            )
            .order_by(DavResource.id)
        )
        return list((await session.scalars(stmt)).all())

    async def add(self, session: AsyncSession, resource: DavResource) -> DavResource:
        session.add(resource)
        await session.flush()
        return resource

    async def list_deleted_for_user(
        self,
        session: AsyncSession,
        user_id: int,
        *,
        component_type: str | None = None,
        limit: int,
        before_deleted_at: datetime | None = None,
        before_id: int | None = None,
    ) -> list[DavResource]:
        stmt = (
            select(DavResource)
            .join(DavCollection, DavCollection.id == DavResource.collection_id)
            .where(
                DavCollection.user_id == user_id,
                DavCollection.deleted_at.is_(None),
                DavResource.deleted_at.is_not(None),
            )
        )
        if component_type is not None:
            stmt = stmt.where(DavResource.component_type == component_type)
        if before_deleted_at is not None and before_id is not None:
            stmt = stmt.where(
                or_(
                    DavResource.deleted_at < before_deleted_at,
                    and_(
                        DavResource.deleted_at == before_deleted_at,
                        DavResource.id < before_id,
                    ),
                )
            )
        stmt = stmt.order_by(DavResource.deleted_at.desc(), DavResource.id.desc()).limit(limit)
        return list((await session.scalars(stmt)).all())
