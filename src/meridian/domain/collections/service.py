"""集合 CRUD、默认集、只读判定。

事务边界：调用方持有 session。写方法只 flush，不 commit。
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import get_clock
from meridian.core.errors import (
    ConflictError,
    InvalidPayloadError,
    NotFoundError,
    ReadOnlyCollectionError,
)
from meridian.core.ids import is_valid_slug, slugify
from meridian.db.models.collection import DavCollection
from meridian.db.types import ActorType, ChangeSource, CollectionType, SourceType
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.repository import CollectionRepository

if TYPE_CHECKING:
    from meridian.domain.resources.schemas import WriteMeta

_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


class _Unset:
    __slots__ = ()


_UNSET = _Unset()
UNSET = _UNSET


def _normalize_color(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    if stripped == "":
        return None
    if _COLOR_RE.fullmatch(stripped) is None:
        raise InvalidPayloadError("颜色必须是 #RRGGBB", color=value)
    return stripped


class CollectionService:
    def __init__(self) -> None:
        self._repo = CollectionRepository()

    async def get(self, session: AsyncSession, collection_id: int) -> DavCollection:
        collection = await self._repo.get(session, collection_id)
        if collection is None or collection.deleted_at is not None:
            raise NotFoundError("集合不存在", collection_id=collection_id)
        return collection

    async def get_owned(
        self, session: AsyncSession, user_id: int, collection_id: int
    ) -> DavCollection:
        """按 id 读取当前用户的集合。跨用户返回 not_found。只查询。"""
        collection = await self.get(session, collection_id)
        if collection.user_id != user_id:
            raise NotFoundError("集合不存在", collection_id=collection_id)
        return collection

    async def get_for_update(self, session: AsyncSession, collection_id: int) -> DavCollection:
        collection = await self._repo.get_for_update(session, collection_id)
        if collection is None or collection.deleted_at is not None:
            raise NotFoundError("集合不存在", collection_id=collection_id)
        return collection

    def assert_writable(self, collection: DavCollection) -> None:
        if collection.source_type != SourceType.LOCAL:
            raise ReadOnlyCollectionError(
                "只读集合不允许写入",
                collection_id=collection.id,
                source_type=collection.source_type,
            )

    async def ensure_defaults(
        self, session: AsyncSession, user_id: int, runtime: RuntimeSettings
    ) -> tuple[DavCollection, DavCollection, DavCollection]:
        """确保用户拥有默认日历、联系人与 Highlights 集合。

        事务边界：调用方持有 session；只 flush，不 commit。
        副作用：可能插入最多三条 dav_collections。
        """
        calendar_slug = runtime.collections.default_calendar_slug
        contacts_slug = runtime.collections.default_contacts_slug
        calendar = await self._repo.get_by_slug(
            session, user_id, CollectionType.CALENDAR, calendar_slug
        )
        if calendar is None:
            calendar = await self._repo.add(
                session,
                DavCollection(
                    user_id=user_id,
                    type=CollectionType.CALENDAR,
                    slug=calendar_slug,
                    name=runtime.collections.default_calendar_name,
                    source_type=SourceType.LOCAL,
                    supported_components=["VEVENT", "VTODO"],
                    display_order=0,
                ),
            )
        contacts = await self._repo.get_by_slug(
            session, user_id, CollectionType.ADDRESSBOOK, contacts_slug
        )
        if contacts is None:
            contacts = await self._repo.add(
                session,
                DavCollection(
                    user_id=user_id,
                    type=CollectionType.ADDRESSBOOK,
                    slug=contacts_slug,
                    name=runtime.collections.default_contacts_name,
                    source_type=SourceType.LOCAL,
                    supported_components=["VCARD"],
                    display_order=1,
                ),
            )
        highlights = await self.ensure_highlights(session, user_id, runtime)
        return calendar, contacts, highlights

    async def ensure_highlights(
        self, session: AsyncSession, user_id: int, runtime: RuntimeSettings
    ) -> DavCollection:
        """确保用户有 Highlights 集合。

        事务边界：调用方持有 session；只 flush，不 commit。
        副作用：可能插入一条 dav_collections。
        """
        slug = runtime.collections.default_highlights_slug
        existing = await self._repo.get_by_slug(session, user_id, CollectionType.CALENDAR, slug)
        if existing is not None:
            if existing.source_type == SourceType.GENERATED:
                return existing
            existing.slug = await self.allocate_slug(
                session,
                user_id,
                CollectionType.CALENDAR,
                existing.name or slug,
                reserved={slug},
            )
            await session.flush()
        return await self.create_with_slug(
            session,
            user_id=user_id,
            collection_type=CollectionType.CALENDAR,
            slug=slug,
            name=runtime.collections.default_highlights_name,
            supported_components=["VEVENT", "VTODO"],
            display_order=2,
            source_type=SourceType.GENERATED,
            runtime=runtime,
        )

    async def create(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        collection_type: str,
        name: str,
        supported_components: list[str],
    ) -> DavCollection:
        slug = await self.allocate_slug(session, user_id, collection_type, name)
        return await self._repo.add(
            session,
            DavCollection(
                user_id=user_id,
                type=collection_type,
                slug=slug,
                name=name,
                source_type=SourceType.LOCAL,
                supported_components=supported_components,
            ),
        )

    async def list_for_user(self, session: AsyncSession, user_id: int) -> list[DavCollection]:
        return await self._repo.list_for_user(session, user_id)

    async def list_calendars(self, session: AsyncSession, user_id: int) -> list[DavCollection]:
        return [
            collection
            for collection in await self.list_for_user(session, user_id)
            if collection.type == CollectionType.CALENDAR
        ]

    async def list_addressbooks(self, session: AsyncSession, user_id: int) -> list[DavCollection]:
        return [
            collection
            for collection in await self.list_for_user(session, user_id)
            if collection.type == CollectionType.ADDRESSBOOK
        ]

    async def get_by_slug(
        self,
        session: AsyncSession,
        user_id: int,
        collection_type: str,
        slug: str,
    ) -> DavCollection:
        collection = await self._repo.get_by_slug(session, user_id, collection_type, slug)
        if collection is None:
            raise NotFoundError("集合不存在", slug=slug)
        return collection

    async def create_with_slug(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        collection_type: str,
        slug: str,
        name: str,
        supported_components: list[str] | None = None,
        description: str | None = None,
        color: str | None = None,
        display_order: int = 0,
        source_type: str = SourceType.LOCAL,
        runtime: RuntimeSettings | None = None,
    ) -> DavCollection:
        """按 URL slug 创建集合。slug 已存在则 ConflictError（DAV 映射为 405）。

        事务边界：调用方持有 session；只 flush，不 commit。
        用户创建的日历不能占用 Highlights 保留 slug。
        """
        if not is_valid_slug(slug):
            raise InvalidPayloadError("非法 slug", slug=slug)
        try:
            source_type = SourceType(source_type)
        except ValueError:
            raise InvalidPayloadError("非法 source_type", source_type=source_type) from None
        if (
            runtime is not None
            and collection_type == CollectionType.CALENDAR
            and source_type != SourceType.GENERATED
            and slug == runtime.collections.default_highlights_slug
        ):
            raise ConflictError("slug 由系统 Highlights 集合保留", slug=slug)
        existing = await self._repo.get_by_slug(session, user_id, collection_type, slug)
        if existing is not None:
            raise ConflictError("集合已存在", slug=slug)
        if collection_type == CollectionType.CALENDAR:
            components = supported_components or ["VEVENT", "VTODO"]
        else:
            components = supported_components or ["VCARD"]
        normalized_color = _normalize_color(color) if color is not None else None
        stripped = name.strip()
        if not stripped:
            raise InvalidPayloadError("集合名称不能为空")
        return await self._repo.add(
            session,
            DavCollection(
                user_id=user_id,
                type=collection_type,
                slug=slug,
                name=stripped,
                description=description,
                color=normalized_color,
                display_order=display_order,
                source_type=source_type,
                supported_components=components,
            ),
        )

    async def allocate_slug(
        self,
        session: AsyncSession,
        user_id: int,
        collection_type: str,
        name: str,
        *,
        reserved: set[str] | None = None,
    ) -> str:
        base = slugify(name)
        if not is_valid_slug(base):
            base = "collection"
        blocked = reserved or set()
        candidate = base
        suffix = 2
        while candidate in blocked or await self._repo.get_by_slug(
            session, user_id, collection_type, candidate
        ):
            candidate = f"{base}-{suffix}"
            suffix += 1
        return candidate

    async def update(
        self,
        session: AsyncSession,
        collection_id: int,
        *,
        name: str | _Unset = _UNSET,
        description: str | _Unset | None = _UNSET,
        color: str | _Unset | None = _UNSET,
        display_order: int | _Unset = _UNSET,
        calendar_timezone: str | _Unset | None = _UNSET,
    ) -> DavCollection:
        """更新集合可写字段。

        事务边界：调用方持有 session；本方法只 flush，不 commit。
        副作用：仅写入 name / description / color / display_order /
        calendar_timezone。generated 与 external 集合只允许 color /
        display_order；name / description / calendar_timezone 仍拒绝。
        不递增 sync_seq，不写入 collection_changes。
        """
        collection = await self.get_for_update(session, collection_id)
        if collection.source_type in (SourceType.GENERATED, SourceType.EXTERNAL):
            if any(
                not isinstance(field, _Unset) for field in (name, description, calendar_timezone)
            ):
                raise ReadOnlyCollectionError(
                    "只读集合只允许修改颜色与排序",
                    collection_id=collection.id,
                    source_type=collection.source_type,
                )
        else:
            self.assert_writable(collection)

        if not isinstance(name, _Unset):
            stripped = name.strip()
            if not stripped:
                raise InvalidPayloadError("集合名称不能为空")
            collection.name = stripped
        if not isinstance(description, _Unset):
            collection.description = description
        if not isinstance(color, _Unset):
            collection.color = _normalize_color(color)
        if not isinstance(display_order, _Unset):
            collection.display_order = display_order
        if not isinstance(calendar_timezone, _Unset):
            collection.calendar_timezone = calendar_timezone

        await session.flush()
        return collection

    async def soft_delete(
        self,
        session: AsyncSession,
        collection_id: int,
        *,
        runtime: RuntimeSettings,
        meta: WriteMeta | None = None,
    ) -> DavCollection:
        """软删除集合及其存活资源。

        事务边界：调用方持有 session；本方法只 flush，不 commit。
        副作用：对每个存活资源调用 ResourceService.delete（历史版本 +
        collection_changes 删除记录），然后将集合自身标记 deleted_at 墓碑。
        不为集合单独写入 collection_changes。
        external 集合允许整集退订（跳过 assert_writable）；子资源走
        sync 通道软删除。generated 集合仍拒绝。
        """
        from meridian.domain.resources.repository import ResourceRepository
        from meridian.domain.resources.schemas import WriteMeta
        from meridian.domain.resources.service import ResourceService

        collection = await self.get_for_update(session, collection_id)
        if collection.source_type != SourceType.EXTERNAL:
            self.assert_writable(collection)

        live = await ResourceRepository().list_live(session, collection_id)
        resource_service = ResourceService(runtime)
        child_meta = (
            WriteMeta(
                actor_type=ActorType.EXTERNAL,
                source=ChangeSource.SYNC,
                actor_id=meta.actor_id if meta else None,
            )
            if collection.source_type == SourceType.EXTERNAL
            else meta
        )
        for resource in live:
            await resource_service.delete(session, resource_id=resource.id, meta=child_meta)

        await session.refresh(collection)
        collection.deleted_at = get_clock().now()
        await session.flush()
        return collection
