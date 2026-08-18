"""联系人结构化写入管线：create / PATCH / PHOTO / 电话数字。"""

from __future__ import annotations

import base64
import uuid
from collections.abc import Callable

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.db.models.collection import DavCollection
from meridian.db.models.contact_index import ContactPhone
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.contacts.schemas import ContactFields, ContactValue
from meridian.domain.contacts.service import ContactService
from meridian.domain.contacts.write import ContactWriteService
from meridian.domain.resources.schemas import WriteMeta
from meridian.domain.resources.service import ResourceService
from meridian.domain.users.service import UserService
from meridian.formats.vcard.parse import digits_only, parse
from tests.conftest import TEST_USER_TZID

pytestmark = pytest.mark.integration

_TINY_JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsL"
    "DBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/"
    "wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAA"
    "AAAAAAAAAAAAAAD/2gAIAQEAAD8AKp//2Q=="
)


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


def _writer(runtime: RuntimeSettings) -> tuple[ResourceService, ContactWriteService]:
    resources = ResourceService(runtime)
    return resources, ContactWriteService(resources)


def _rest_meta(user_id: int) -> WriteMeta:
    return WriteMeta(source="rest", actor_id=user_id)


async def test_create_parses_fn_email_phone(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, contacts = await _user_and_contacts(db_session, runtime_settings)
    resources, writer = _writer(runtime_settings)
    created = await writer.create(
        db_session,
        user_id,
        contacts.id,
        ContactFields(
            fn="Ada Lovelace",
            emails=[ContactValue("ada@example.test")],
            phones=[ContactValue("+1 (555) 0100")],
        ),
        _rest_meta(user_id),
    )
    resource = await resources.get_owned(db_session, user_id, created.resource_id)
    parsed = parse(resource.raw_data)
    assert parsed.fn == "Ada Lovelace"
    assert parsed.emails[0].value == "ada@example.test"
    assert parsed.phones[0].value == "+1 (555) 0100"
    assert created.created is True
    assert created.component_type == "VCARD"


async def test_patch_one_field_keeps_x_props_via_pipeline(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    vcf_fixture: Callable[[str], bytes],
) -> None:
    user_id, contacts = await _user_and_contacts(db_session, runtime_settings)
    resources, writer = _writer(runtime_settings)
    seeded = await resources.put(
        db_session,
        collection_id=contacts.id,
        href="unknown-x.vcf",
        raw_data=vcf_fixture("unknown-x-props.vcf"),
        meta=_rest_meta(user_id),
    )
    await writer.update(
        db_session,
        user_id,
        seeded.resource_id,
        ContactFields(fn="Patched Name"),
        _rest_meta(user_id),
    )
    resource = await resources.get_owned(db_session, user_id, seeded.resource_id)
    parsed = parse(resource.raw_data)
    assert parsed.fn == "Patched Name"
    expected = {f"X-FOO-{index}" for index in range(1, 11)}
    assert expected <= set(parsed.x_prop_names)
    assert expected <= set(parsed.custom_fields)


async def test_photo_set_delete_flips_has_photo_projection(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, contacts = await _user_and_contacts(db_session, runtime_settings)
    resources, writer = _writer(runtime_settings)
    created = await writer.create(
        db_session,
        user_id,
        contacts.id,
        ContactFields(fn="Photo Person"),
        _rest_meta(user_id),
    )
    contacts_svc = ContactService()
    before = await contacts_svc.get(db_session, created.resource_id)
    assert before is not None
    assert before.has_photo is False
    assert before.photo_hash is None

    await writer.set_photo(
        db_session,
        user_id,
        created.resource_id,
        _TINY_JPEG,
        "image/jpeg",
        _rest_meta(user_id),
    )
    after_set = await contacts_svc.get(db_session, created.resource_id)
    assert after_set is not None
    assert after_set.has_photo is True
    assert after_set.photo_hash is not None
    assert len(after_set.photo_hash) == 64
    data, mime = await writer.get_photo(db_session, user_id, created.resource_id)
    assert data == _TINY_JPEG
    assert mime == "image/jpeg"

    await writer.delete_photo(db_session, user_id, created.resource_id, _rest_meta(user_id))
    after_del = await contacts_svc.get(db_session, created.resource_id)
    assert after_del is not None
    assert after_del.has_photo is False
    assert after_del.photo_hash is None
    resource = await resources.get_owned(db_session, user_id, created.resource_id)
    assert parse(resource.raw_data).has_photo is False


async def test_phone_digits_stored_on_contact_phones(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, contacts = await _user_and_contacts(db_session, runtime_settings)
    _, writer = _writer(runtime_settings)
    phone = "+1 (555) 010-8765"
    created = await writer.create(
        db_session,
        user_id,
        contacts.id,
        ContactFields(fn="Digits", phones=[ContactValue(phone)]),
        _rest_meta(user_id),
    )
    row = await db_session.scalar(
        select(ContactPhone).where(ContactPhone.resource_id == created.resource_id)
    )
    assert row is not None
    assert row.value == phone
    assert row.value_digits == digits_only(phone)
    assert row.value_digits == "15550108765"


async def test_hashtag_on_fn_via_pipeline(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, contacts = await _user_and_contacts(db_session, runtime_settings)
    resources, writer = _writer(runtime_settings)
    created = await writer.create(
        db_session,
        user_id,
        contacts.id,
        ContactFields(fn="Ada Lovelace #work"),
        _rest_meta(user_id),
    )
    resource = await resources.get_owned(db_session, user_id, created.resource_id)
    parsed = parse(resource.raw_data)
    assert parsed.fn == "Ada Lovelace"
    assert "#" not in (parsed.fn or "")
    assert "work" in {item.casefold() for item in parsed.categories}
