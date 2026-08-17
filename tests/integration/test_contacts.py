"""联系人查询 API。"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.ids import new_href
from meridian.db.models.collection import DavCollection
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.contacts.service import ContactService
from meridian.domain.resources.service import ResourceService
from meridian.domain.tags.repository import TagRepository
from meridian.domain.users.service import UserService
from tests.conftest import TEST_USER_TZID

pytestmark = pytest.mark.integration


def _vcard(
    *,
    uid: str,
    fn: str,
    n: str,
    org: str | None = None,
    email: str | None = None,
    tel: str | None = None,
    extra: str = "",
) -> bytes:
    lines = [
        "BEGIN:VCARD",
        "VERSION:3.0",
        f"UID:{uid}",
        f"FN:{fn}",
        f"N:{n}",
    ]
    if org:
        lines.append(f"ORG:{org}")
    if email:
        lines.append(f"EMAIL;TYPE=INTERNET:{email}")
    if tel:
        lines.append(f"TEL;TYPE=CELL:{tel}")
    if extra:
        lines.extend(line for line in extra.splitlines() if line)
    lines.append("END:VCARD")
    return "\n".join(lines).encode()


async def _user_and_contacts(
    session: AsyncSession, runtime: RuntimeSettings
) -> tuple[int, DavCollection]:
    name = f"u-{uuid.uuid4().hex[:12]}"
    user = await UserService().create_user(
        session, username=name, password="pw", tzid=TEST_USER_TZID, runtime=runtime
    )
    contacts = await session.scalar(
        select(DavCollection).where(
            DavCollection.user_id == user.id,
            DavCollection.slug == "contacts",
            DavCollection.deleted_at.is_(None),
        )
    )
    assert contacts is not None
    return user.id, contacts


async def _put_contact(
    session: AsyncSession,
    runtime: RuntimeSettings,
    collection_id: int,
    raw: bytes,
) -> int:
    created = await ResourceService(runtime).put(
        session,
        collection_id=collection_id,
        href=new_href(addressbook=True),
        raw_data=raw,
    )
    return created.resource_id


async def test_search_email_phone_and_custom_fields(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    _user_id, contacts = await _user_and_contacts(db_session, runtime_settings)
    ada_id = await _put_contact(
        db_session,
        runtime_settings,
        contacts.id,
        _vcard(
            uid="ada@meridian.test",
            fn="Ada Lovelace",
            n="Lovelace;Ada;;;",
            org="Analytical Engines",
            email="ada@example.test",
            tel="+1-555-010-87654321",
            extra="CATEGORIES:work\nX-GITHUB:ada-lovelace\nX-SCHOOL:Cambridge",
        ),
    )
    charles_id = await _put_contact(
        db_session,
        runtime_settings,
        contacts.id,
        _vcard(
            uid="charles@meridian.test",
            fn="Charles Babbage",
            n="Babbage;Charles;;;",
            org="Royal Society",
            email="charles@example.test",
            tel="+44 20 7946 0958",
        ),
    )

    service = ContactService()
    listed = await service.list_for_collection(db_session, contacts.id)
    assert {row.resource_id for row in listed} == {ada_id, charles_id}

    by_fn = await service.search(db_session, contacts.id, "Ada")
    assert [row.resource_id for row in by_fn] == [ada_id]
    by_org = await service.search(db_session, contacts.id, "Analytical")
    assert [row.resource_id for row in by_org] == [ada_id]
    by_other_org = await service.search(db_session, contacts.id, "Royal")
    assert [row.resource_id for row in by_other_org] == [charles_id]

    by_email = await service.find_by_email(db_session, contacts.id, "ADA@EXAMPLE.TEST")
    assert [row.resource_id for row in by_email] == [ada_id]
    assert await service.find_by_email(db_session, contacts.id, "missing@example.test") == []

    by_phone = await service.match_phone_suffix(
        db_session,
        contacts.id,
        "8765-4321",
        suffix_digits=runtime_settings.contacts.phone_suffix_digits,
    )
    assert [row.resource_id for row in by_phone] == [ada_id]
    formatted = await service.match_phone_suffix(
        db_session,
        contacts.id,
        "+1 (555) 8765-4321",
        suffix_digits=runtime_settings.contacts.phone_suffix_digits,
    )
    assert [row.resource_id for row in formatted] == [ada_id]
    assert (
        await service.match_phone_suffix(
            db_session,
            contacts.id,
            "1234567",
            suffix_digits=runtime_settings.contacts.phone_suffix_digits,
        )
        == []
    )

    idx = await service.get(db_session, ada_id)
    assert idx is not None
    assert idx.custom_fields.get("X-GITHUB") == "ada-lovelace"
    assert idx.custom_fields.get("X-SCHOOL") == "Cambridge"
    assert idx.search_vector
    tags = await TagRepository().list_for_resource(db_session, ada_id)
    assert [tag.name for tag in tags] == ["work"]
