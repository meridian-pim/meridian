"""联系人投影。"""

from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.db.models.contact_index import (
    ContactAddress,
    ContactDate,
    ContactEmail,
    ContactIndex,
    ContactPhone,
)
from meridian.db.models.resource import DavResource
from meridian.formats.vcard.parse import ParsedContact, digits_only


class ContactService:
    async def rebuild_projection(
        self,
        session: AsyncSession,
        resource: DavResource,
        parsed: ParsedContact,
    ) -> None:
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
        for model in (ContactEmail, ContactPhone, ContactAddress, ContactDate, ContactIndex):
            await session.execute(delete(model).where(model.resource_id == resource_id))
        await session.flush()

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
