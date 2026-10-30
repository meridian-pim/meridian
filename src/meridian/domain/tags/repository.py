"""标签仓储。"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal, cast

from sqlalchemy import and_, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.db.models.resource import DavResource
from meridian.db.models.tag import ResourceTag, Tag
from meridian.db.types import ComponentType


class TagRepository:
    async def get_by_name(self, session: AsyncSession, user_id: int, name: str) -> Tag | None:
        stmt = select(Tag).where(Tag.user_id == user_id, Tag.name == name)
        return cast(Tag | None, await session.scalar(stmt))

    async def add(self, session: AsyncSession, tag: Tag) -> Tag:
        session.add(tag)
        await session.flush()
        return tag

    async def delete(self, session: AsyncSession, tag: Tag) -> None:
        await session.delete(tag)
        await session.flush()

    async def replace_resource_tags(
        self,
        session: AsyncSession,
        resource_id: int,
        tag_ids: list[int],
        *,
        clear: bool = True,
    ) -> None:
        if clear:
            await session.execute(delete(ResourceTag).where(ResourceTag.resource_id == resource_id))
        for tag_id in tag_ids:
            session.add(ResourceTag(resource_id=resource_id, tag_id=tag_id))

    async def list_for_resources(
        self,
        session: AsyncSession,
        resource_ids: Sequence[int],
        *,
        order_by: Literal["display", "name"] = "display",
    ) -> dict[int, list[Tag]]:
        """按用户显示顺序或兼容名称顺序批量读取资源标签。"""
        grouped: dict[int, list[Tag]] = {int(resource_id): [] for resource_id in resource_ids}
        if not resource_ids:
            return grouped
        tag_order = (Tag.sort_order, Tag.id) if order_by == "display" else (Tag.name,)
        stmt = (
            select(ResourceTag.resource_id, Tag)
            .join(Tag, Tag.id == ResourceTag.tag_id)
            .where(ResourceTag.resource_id.in_(resource_ids))
            .order_by(ResourceTag.resource_id, *tag_order)
        )
        for resource_id, tag in (await session.execute(stmt)).all():
            grouped[int(resource_id)].append(tag)
        return grouped

    async def list_for_resource(
        self,
        session: AsyncSession,
        resource_id: int,
        *,
        order_by: Literal["display", "name"] = "display",
    ) -> list[Tag]:
        """按用户显示顺序或兼容名称顺序读取资源标签。"""
        tag_order = (Tag.sort_order, Tag.id) if order_by == "display" else (Tag.name,)
        stmt = (
            select(Tag)
            .join(ResourceTag, ResourceTag.tag_id == Tag.id)
            .where(ResourceTag.resource_id == resource_id)
            .order_by(*tag_order)
        )
        return list((await session.scalars(stmt)).all())

    async def list_for_user(
        self, session: AsyncSession, user_id: int, *, for_update: bool = False
    ) -> list[Tag]:
        """读取用户标签目录；需要写入顺序时可锁定现有标签行。"""
        stmt = select(Tag).where(Tag.user_id == user_id).order_by(Tag.sort_order, Tag.id)
        if for_update:
            stmt = stmt.with_for_update()
        return list((await session.scalars(stmt)).all())

    async def next_sort_order(self, session: AsyncSession, user_id: int) -> int:
        """返回当前用户标签目录末尾之后的顺序值。"""
        current = await session.scalar(
            select(func.max(Tag.sort_order)).where(Tag.user_id == user_id)
        )
        return 0 if current is None else int(current) + 1

    async def list_live_resources(
        self, session: AsyncSession, tag_id: int, *, limit: int | None = None
    ) -> list[DavResource]:
        stmt = (
            select(DavResource)
            .join(ResourceTag, ResourceTag.resource_id == DavResource.id)
            .where(
                ResourceTag.tag_id == tag_id,
                DavResource.deleted_at.is_(None),
            )
            .order_by(DavResource.id)
        )
        if limit is not None:
            stmt = stmt.limit(limit)
        return list((await session.scalars(stmt)).all())

    async def count_live_resources(self, session: AsyncSession, tag_id: int) -> int:
        stmt = (
            select(func.count())
            .select_from(DavResource)
            .join(ResourceTag, ResourceTag.resource_id == DavResource.id)
            .where(
                ResourceTag.tag_id == tag_id,
                DavResource.deleted_at.is_(None),
            )
        )
        return int(await session.scalar(stmt) or 0)

    async def list_with_counts(
        self,
        session: AsyncSession,
        user_id: int,
        *,
        order_by: Literal["display", "name"] = "display",
    ) -> list[tuple[Tag, int, int, int]]:
        event_count = func.count(DavResource.id).filter(
            DavResource.component_type == ComponentType.VEVENT
        )
        task_count = func.count(DavResource.id).filter(
            DavResource.component_type == ComponentType.VTODO
        )
        contact_count = func.count(DavResource.id).filter(
            DavResource.component_type == ComponentType.VCARD
        )
        stmt = (
            select(Tag, event_count, task_count, contact_count)
            .outerjoin(ResourceTag, ResourceTag.tag_id == Tag.id)
            .outerjoin(
                DavResource,
                and_(
                    DavResource.id == ResourceTag.resource_id,
                    DavResource.deleted_at.is_(None),
                ),
            )
            .where(Tag.user_id == user_id)
            .group_by(Tag.id)
            .order_by(
                *((Tag.sort_order, Tag.id) if order_by == "display" else (Tag.name,))
            )
        )
        rows = (await session.execute(stmt)).all()
        return [
            (tag, int(events), int(tasks), int(contacts)) for tag, events, tasks, contacts in rows
        ]
