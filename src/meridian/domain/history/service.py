"""历史版本只追加。"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.errors import NotFoundError
from meridian.db.models.collection import DavCollection
from meridian.db.models.resource import DavResource
from meridian.db.models.version import ResourceVersion


class HistoryService:
    async def next_version_no(self, session: AsyncSession, resource_id: int) -> int:
        current = await session.scalar(
            select(func.max(ResourceVersion.version_no)).where(
                ResourceVersion.resource_id == resource_id
            )
        )
        return int(current or 0) + 1

    async def append(
        self,
        session: AsyncSession,
        *,
        resource_id: int,
        raw_data: str | None,
        etag: str | None,
        content_hash: str | None,
        change_type: str,
        actor_type: str,
        actor_id: int | None,
        source: str,
        client_info: str | None,
        restored_from: int | None = None,
    ) -> ResourceVersion:
        version = ResourceVersion(
            resource_id=resource_id,
            version_no=await self.next_version_no(session, resource_id),
            raw_data=raw_data,
            etag=etag,
            content_hash=content_hash,
            change_type=change_type,
            actor_type=actor_type,
            actor_id=actor_id,
            source=source,
            client_info=client_info,
            restored_from=restored_from,
        )
        session.add(version)
        await session.flush()
        return version

    async def list_versions(self, session: AsyncSession, resource_id: int) -> list[ResourceVersion]:
        stmt = (
            select(ResourceVersion)
            .where(ResourceVersion.resource_id == resource_id)
            .order_by(ResourceVersion.version_no)
        )
        return list((await session.scalars(stmt)).all())

    async def list_for_user(
        self, session: AsyncSession, user_id: int, resource_id: int
    ) -> list[ResourceVersion]:
        """当前用户拥有的资源的版本列表。跨用户返回 not_found，避免泄露存在性。

        事务边界：调用方持有 session；只查询，不 flush。
        通过 dav_resources ⋈ dav_collections.user_id 校验归属（含已软删资源）。
        """
        await self._assert_owned(session, user_id, resource_id)
        return await self.list_versions(session, resource_id)

    async def get_version(
        self, session: AsyncSession, resource_id: int, version_no: int
    ) -> ResourceVersion:
        stmt = select(ResourceVersion).where(
            ResourceVersion.resource_id == resource_id,
            ResourceVersion.version_no == version_no,
        )
        version = await session.scalar(stmt)
        if version is None:
            raise NotFoundError("版本不存在", resource_id=resource_id, version_no=version_no)
        return version

    async def last_content(self, session: AsyncSession, resource_id: int) -> ResourceVersion:
        stmt = (
            select(ResourceVersion)
            .where(
                ResourceVersion.resource_id == resource_id,
                ResourceVersion.raw_data.is_not(None),
            )
            .order_by(ResourceVersion.version_no.desc())
            .limit(1)
        )
        version = await session.scalar(stmt)
        if version is None or version.raw_data is None:
            raise NotFoundError("没有可恢复的内容", resource_id=resource_id)
        return version

    async def _assert_owned(self, session: AsyncSession, user_id: int, resource_id: int) -> None:
        stmt = (
            select(DavResource.id)
            .join(DavCollection, DavCollection.id == DavResource.collection_id)
            .where(DavResource.id == resource_id, DavCollection.user_id == user_id)
        )
        found = await session.scalar(stmt)
        if found is None:
            raise NotFoundError("资源不存在", resource_id=resource_id)
