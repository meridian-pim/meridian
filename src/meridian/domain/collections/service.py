"""集合 CRUD、默认集、只读判定。

事务边界：调用方持有 session。ensure_defaults 只 flush，不 commit。
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.errors import NotFoundError, ReadOnlyCollectionError
from meridian.core.ids import is_valid_slug, slugify
from meridian.db.models.collection import DavCollection
from meridian.db.types import CollectionType, SourceType
from meridian.domain.collections.repository import CollectionRepository

DEFAULT_CALENDAR_SLUG = "calendar"
DEFAULT_CONTACTS_SLUG = "contacts"


class CollectionService:
    def __init__(self) -> None:
        self._repo = CollectionRepository()

    async def get(self, session: AsyncSession, collection_id: int) -> DavCollection:
        collection = await self._repo.get(session, collection_id)
        if collection is None or collection.deleted_at is not None:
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
        self, session: AsyncSession, user_id: int
    ) -> tuple[DavCollection, DavCollection]:
        calendar = await self._repo.get_by_slug(
            session, user_id, CollectionType.CALENDAR, DEFAULT_CALENDAR_SLUG
        )
        if calendar is None:
            calendar = await self._repo.add(
                session,
                DavCollection(
                    user_id=user_id,
                    type=CollectionType.CALENDAR,
                    slug=DEFAULT_CALENDAR_SLUG,
                    name="Calendar",
                    source_type=SourceType.LOCAL,
                    supported_components=["VEVENT", "VTODO"],
                    display_order=0,
                ),
            )
        contacts = await self._repo.get_by_slug(
            session, user_id, CollectionType.ADDRESSBOOK, DEFAULT_CONTACTS_SLUG
        )
        if contacts is None:
            contacts = await self._repo.add(
                session,
                DavCollection(
                    user_id=user_id,
                    type=CollectionType.ADDRESSBOOK,
                    slug=DEFAULT_CONTACTS_SLUG,
                    name="Contacts",
                    source_type=SourceType.LOCAL,
                    supported_components=["VCARD"],
                    display_order=1,
                ),
            )
        return calendar, contacts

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

    async def allocate_slug(
        self, session: AsyncSession, user_id: int, collection_type: str, name: str
    ) -> str:
        base = slugify(name)
        if not is_valid_slug(base):
            base = "collection"
        candidate = base
        suffix = 2
        while await self._repo.get_by_slug(session, user_id, collection_type, candidate):
            candidate = f"{base}-{suffix}"
            suffix += 1
        return candidate
