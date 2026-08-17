"""联系人投影与查询。

事务边界：调用方持有 session。写方法只 flush，不 commit；查询方法无副作用。
"""

from __future__ import annotations

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.db.models.contact_index import (
    ContactAddress,
    ContactDate,
    ContactEmail,
    ContactIndex,
    ContactPhone,
)
from meridian.db.models.resource import DavResource
from meridian.domain.contacts.repository import ContactRepository
from meridian.domain.contacts.schemas import (
    normalize_email,
    normalize_search_text,
    parse_phone_suffix,
)
from meridian.formats.vcard.parse import ParsedContact, digits_only


class ContactService:
    def __init__(self) -> None:
        self._repo = ContactRepository()

    async def rebuild_projection(
        self,
        session: AsyncSession,
        resource: DavResource,
        parsed: ParsedContact,
    ) -> None:
        """按解析结果重建联系人投影。

        事务边界：调用方持有 session；本方法只 flush，不 commit。
        """
        await self.clear_projection(session, resource.id)
        session.add(
            ContactIndex(
                resource_id=resource.id,
                collection_id=resource.collection_id,
                display_name=parsed.fn,
                sort_name=(parsed.family_name or parsed.fn or "").casefold(),
                family_name=parsed.family_name,
                given_name=parsed.given_name,
                additional_name=parsed.additional_name,
                name_prefix=parsed.name_prefix,
                name_suffix=parsed.name_suffix,
                nickname=parsed.nickname,
                organization=parsed.organization,
                job_title=parsed.job_title,
                notes=parsed.notes,
                has_photo=parsed.has_photo,
                photo_hash=parsed.photo_hash,
                custom_fields=dict(parsed.custom_fields),
            )
        )
        for email in parsed.emails:
            session.add(
                ContactEmail(
                    resource_id=resource.id,
                    value=email.value,
                    label=email.label,
                    is_preferred=email.preferred,
                    position=email.position,
                )
            )
        for phone in parsed.phones:
            session.add(
                ContactPhone(
                    resource_id=resource.id,
                    value=phone.value,
                    value_digits=digits_only(phone.value),
                    label=phone.label,
                    is_preferred=phone.preferred,
                    position=phone.position,
                )
            )
        for address in parsed.addresses:
            session.add(
                ContactAddress(
                    resource_id=resource.id,
                    label=address.label,
                    street=address.street,
                    locality=address.locality,
                    region=address.region,
                    postal_code=address.postal_code,
                    country=address.country,
                    formatted=address.formatted,
                    position=address.position,
                )
            )
        for contact_date in parsed.dates:
            session.add(
                ContactDate(
                    resource_id=resource.id,
                    kind=contact_date.kind,
                    label=contact_date.label,
                    year=contact_date.year,
                    month=contact_date.month,
                    day=contact_date.day,
                    position=contact_date.position,
                )
            )
        await session.flush()

    async def clear_projection(self, session: AsyncSession, resource_id: int) -> None:
        """删除资源上的联系人投影行。

        事务边界：调用方持有 session；本方法只 flush，不 commit。
        """
        for model in (ContactEmail, ContactPhone, ContactAddress, ContactDate, ContactIndex):
            await session.execute(delete(model).where(model.resource_id == resource_id))
        await session.flush()

    async def get(self, session: AsyncSession, resource_id: int) -> ContactIndex | None:
        """按 resource_id 读取投影。

        事务边界：调用方持有 session；本方法只查询，不 flush、不 commit。
        """
        return await self._repo.get(session, resource_id)

    async def list_for_collection(
        self, session: AsyncSession, collection_id: int
    ) -> list[ContactIndex]:
        """列出集合内全部联系人投影。

        事务边界：调用方持有 session；本方法只查询，不 flush、不 commit。
        """
        return await self._repo.list_for_collection(session, collection_id)

    async def search(self, session: AsyncSession, collection_id: int, q: str) -> list[ContactIndex]:
        """按关键词搜索联系人（search_vector 与 display_name）。

        事务边界：调用方持有 session；本方法只查询，不 flush、不 commit。
        无额外副作用。
        """
        query = normalize_search_text(q)
        if not query:
            return []
        return await self._repo.search(session, collection_id, query)

    async def match_phone_suffix(
        self,
        session: AsyncSession,
        collection_id: int,
        phone: str,
        *,
        suffix_digits: int,
    ) -> list[ContactIndex]:
        """用电话号码的后 N 位数字匹配联系人。

        事务边界：调用方持有 session；本方法只查询，不 flush、不 commit。
        无额外副作用。不足 ``suffix_digits`` 位数字时返回空列表。
        """
        suffix = parse_phone_suffix(phone, suffix_digits=suffix_digits)
        if suffix is None:
            return []
        return await self._repo.find_by_phone_suffix(session, collection_id, suffix.digits)

    async def find_by_email(
        self, session: AsyncSession, collection_id: int, email: str
    ) -> list[ContactIndex]:
        """按邮箱精确查找（大小写不敏感）。

        事务边界：调用方持有 session；本方法只查询，不 flush、不 commit。
        无额外副作用。
        """
        normalized = normalize_email(email)
        if not normalized:
            return []
        return await self._repo.find_by_email(session, collection_id, normalized)
