"""联系人投影仓储。只拼 SQLAlchemy 查询，不含业务规则。"""

from __future__ import annotations

from sqlalchemy import func, literal_column, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from meridian.db.models.contact_index import ContactEmail, ContactIndex, ContactPhone

_SIMPLE: ColumnElement[str] = literal_column("'simple'")


class ContactRepository:
    async def get(self, session: AsyncSession, resource_id: int) -> ContactIndex | None:
        return await session.get(ContactIndex, resource_id)

    async def list_for_collection(
        self, session: AsyncSession, collection_id: int
    ) -> list[ContactIndex]:
        stmt = (
            select(ContactIndex)
            .where(ContactIndex.collection_id == collection_id)
            .order_by(ContactIndex.sort_name)
        )
        return list((await session.scalars(stmt)).all())

    async def search(self, session: AsyncSession, collection_id: int, q: str) -> list[ContactIndex]:
        fts = ContactIndex.search_vector.op("@@")(func.plainto_tsquery(_SIMPLE, q))
        name = ContactIndex.display_name.ilike(f"%{q}%")
        stmt = (
            select(ContactIndex)
            .where(ContactIndex.collection_id == collection_id, or_(fts, name))
            .order_by(ContactIndex.sort_name)
        )
        return list((await session.scalars(stmt)).all())

    async def find_by_email(
        self, session: AsyncSession, collection_id: int, email: str
    ) -> list[ContactIndex]:
        stmt = (
            select(ContactIndex)
            .join(ContactEmail, ContactEmail.resource_id == ContactIndex.resource_id)
            .where(
                ContactIndex.collection_id == collection_id,
                func.lower(ContactEmail.value) == email,
            )
            .order_by(ContactIndex.sort_name)
            .distinct()
        )
        return list((await session.scalars(stmt)).all())

    async def find_by_phone_suffix(
        self, session: AsyncSession, collection_id: int, digits: str
    ) -> list[ContactIndex]:
        stmt = (
            select(ContactIndex)
            .join(ContactPhone, ContactPhone.resource_id == ContactIndex.resource_id)
            .where(
                ContactIndex.collection_id == collection_id,
                ContactPhone.value_digits.like("%" + digits),
            )
            .order_by(ContactIndex.sort_name)
            .distinct()
        )
        return list((await session.scalars(stmt)).all())
