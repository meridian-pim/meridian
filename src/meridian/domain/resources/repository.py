"""资源仓储。"""

from __future__ import annotations

from datetime import datetime
from typing import cast

from sqlalchemy import and_, false, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.db.models.collection import DavCollection
from meridian.db.models.resource import DavResource
from meridian.db.models.version import ResourceVersion


class ResourceRepository:
    async def get(self, session: AsyncSession, resource_id: int) -> DavResource | None:
        return cast(DavResource | None, await session.get(DavResource, resource_id))

    async def get_live_by_uid_for_user(
        self,
        session: AsyncSession,
        user_id: int,
        uid: str,
        *,
        include_deleted: bool = False,
        component_type: str | None = None,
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
        if component_type is not None:
            stmt = stmt.where(DavResource.component_type == component_type)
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
        # 等待行锁期间资源可能已被删除重建，必须用锁定行刷新会话内的旧副本。
        stmt = (
            select(DavResource)
            .where(DavResource.id == resource_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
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
        self,
        session: AsyncSession,
        collection_id: int,
        external_href: str,
        *,
        include_deleted: bool = False,
        for_update: bool = False,
    ) -> DavResource | None:
        stmt = select(DavResource).where(
            DavResource.collection_id == collection_id,
            DavResource.external_href == external_href,
        )
        if not include_deleted:
            stmt = stmt.where(DavResource.deleted_at.is_(None))
        if for_update:
            stmt = stmt.with_for_update()
        return cast(DavResource | None, await session.scalar(stmt))

    async def list_for_external_source(
        self,
        session: AsyncSession,
        source_id: int,
        *,
        collection_id: int | None = None,
        for_update: bool = False,
    ) -> list[DavResource]:
        """列出源管理的资源，包含已软删项以支持远端恢复。"""
        stmt = (
            select(DavResource)
            .where(DavResource.external_source_id == source_id)
            .order_by(DavResource.id)
        )
        if collection_id is not None:
            stmt = stmt.where(DavResource.collection_id == collection_id)
        if for_update:
            stmt = stmt.with_for_update()
        return list((await session.scalars(stmt)).all())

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
        component_types: tuple[str, ...] | None = None,
        include_other_types: bool = False,
        restorable_only: bool = False,
        q: str | None = None,
        deleted_after: datetime | None = None,
        deleted_before: datetime | None = None,
        order: str = "desc",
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
        if restorable_only:
            # 与 ResourceService.restore 的可写集合和 last_content 一致。先过滤再分页。
            stmt = stmt.where(
                DavCollection.source_type == "local",
                DavResource.generated_kind.is_(None),
                DavResource.generated_from_id.is_(None),
                select(ResourceVersion.id)
                .where(
                    ResourceVersion.resource_id == DavResource.id,
                    ResourceVersion.raw_data.is_not(None),
                )
                .exists(),
            )
        if component_type is not None:
            stmt = stmt.where(DavResource.component_type == component_type)
        if component_types is not None or include_other_types:
            clauses = []
            if component_types:
                clauses.append(DavResource.component_type.in_(component_types))
            if include_other_types:
                clauses.append(
                    DavResource.component_type.not_in(("VEVENT", "VTODO", "VCARD", "VJOURNAL"))
                )
            stmt = stmt.where(or_(*clauses)) if clauses else stmt.where(false())
        if q:
            escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            stmt = stmt.where(DavResource.raw_data.ilike(f"%{escaped}%", escape="\\"))
        if deleted_after is not None:
            stmt = stmt.where(DavResource.deleted_at >= deleted_after)
        if deleted_before is not None:
            stmt = stmt.where(DavResource.deleted_at < deleted_before)
        if before_deleted_at is not None and before_id is not None:
            if order == "asc":
                stmt = stmt.where(
                    or_(
                        DavResource.deleted_at > before_deleted_at,
                        and_(
                            DavResource.deleted_at == before_deleted_at,
                            DavResource.id > before_id,
                        ),
                    )
                )
            else:
                stmt = stmt.where(
                    or_(
                        DavResource.deleted_at < before_deleted_at,
                        and_(
                            DavResource.deleted_at == before_deleted_at,
                            DavResource.id < before_id,
                        ),
                    )
                )
        ordering = (
            (DavResource.deleted_at.asc(), DavResource.id.asc())
            if order == "asc"
            else (DavResource.deleted_at.desc(), DavResource.id.desc())
        )
        stmt = stmt.order_by(*ordering).limit(limit)
        return list((await session.scalars(stmt)).all())
