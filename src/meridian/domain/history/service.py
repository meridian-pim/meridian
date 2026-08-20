"""历史版本只追加。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.errors import NotFoundError
from meridian.db.models.calendar_index import CalendarIndex
from meridian.db.models.collection import DavCollection
from meridian.db.models.contact_index import ContactIndex
from meridian.db.models.resource import DavResource
from meridian.db.models.user import User
from meridian.db.models.version import ResourceVersion

_KIND_TO_COMPONENT = {
    "event": "VEVENT",
    "task": "VTODO",
    "contact": "VCARD",
}


@dataclass(frozen=True, slots=True)
class GlobalHistoryRow:
    version: ResourceVersion
    href: str
    uid: str | None
    component_type: str
    resource_deleted: bool
    collection_id: int
    collection_type: str
    collection_name: str
    owner_user_id: int
    owner_username: str
    title: str | None


class HistoryService:
    async def next_version_no(self, session: AsyncSession, resource_id: int) -> int:
        current = await session.scalar(
            select(func.max(ResourceVersion.version_no)).where(
                ResourceVersion.resource_id == resource_id
            )
        )
        return int(current or 0) + 1

    async def count_versions(self, session: AsyncSession, resource_id: int) -> int:
        """该资源的历史版本条数（含 delete 记录）。只查询。"""
        total = await session.scalar(
            select(func.count())
            .select_from(ResourceVersion)
            .where(ResourceVersion.resource_id == resource_id)
        )
        return int(total or 0)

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

    async def list_global_page(
        self,
        session: AsyncSession,
        *,
        before: tuple[datetime, int] | None = None,
        limit: int = 50,
        source: str | None = None,
        change_type: str | None = None,
        actor_id: int | None = None,
        owner_user_id: int | None = None,
        kind: str | None = None,
        component_type: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
    ) -> list[GlobalHistoryRow]:
        """跨集合的 ``resource_versions`` 列表。一次 JOIN 取归属与标题。只查询。

        ``before`` 为上一页最后一项 ``(created_at, id)``（不含）。新的在前。
        不返回 ``raw_data`` / 哈希。投影已删的 tombstone 标题可能为空。
        """
        title = func.coalesce(CalendarIndex.summary, ContactIndex.display_name)
        stmt = (
            select(
                ResourceVersion,
                DavResource.href,
                DavResource.uid,
                DavResource.component_type,
                DavResource.deleted_at,
                DavCollection.id,
                DavCollection.type,
                DavCollection.name,
                DavCollection.user_id,
                User.username,
                title,
            )
            .join(DavResource, DavResource.id == ResourceVersion.resource_id)
            .join(DavCollection, DavCollection.id == DavResource.collection_id)
            .join(User, User.id == DavCollection.user_id)
            .outerjoin(CalendarIndex, CalendarIndex.resource_id == DavResource.id)
            .outerjoin(ContactIndex, ContactIndex.resource_id == DavResource.id)
            .order_by(ResourceVersion.created_at.desc(), ResourceVersion.id.desc())
            .limit(limit)
        )
        if source is not None:
            stmt = stmt.where(ResourceVersion.source == source)
        if change_type is not None:
            stmt = stmt.where(ResourceVersion.change_type == change_type)
        if actor_id is not None:
            stmt = stmt.where(ResourceVersion.actor_id == actor_id)
        if owner_user_id is not None:
            stmt = stmt.where(DavCollection.user_id == owner_user_id)
        mapped = _KIND_TO_COMPONENT.get(kind) if kind is not None else None
        wanted_component = component_type or mapped
        if wanted_component is not None:
            stmt = stmt.where(DavResource.component_type == wanted_component)
        if since is not None:
            stmt = stmt.where(ResourceVersion.created_at >= since)
        if until is not None:
            stmt = stmt.where(ResourceVersion.created_at < until)
        if before is not None:
            created_at, row_id = before
            stmt = stmt.where(
                or_(
                    ResourceVersion.created_at < created_at,
                    and_(
                        ResourceVersion.created_at == created_at,
                        ResourceVersion.id < row_id,
                    ),
                )
            )
        rows = (await session.execute(stmt)).all()
        items: list[GlobalHistoryRow] = []
        for (
            version,
            href,
            uid,
            component,
            deleted_at,
            collection_id,
            collection_type,
            collection_name,
            owner_id,
            owner_username,
            row_title,
        ) in rows:
            items.append(
                GlobalHistoryRow(
                    version=version,
                    href=str(href),
                    uid=None if uid is None else str(uid),
                    component_type=str(component),
                    resource_deleted=deleted_at is not None,
                    collection_id=int(collection_id),
                    collection_type=str(collection_type),
                    collection_name=str(collection_name),
                    owner_user_id=int(owner_id),
                    owner_username=str(owner_username),
                    title=None if row_title is None else str(row_title),
                )
            )
        return items
