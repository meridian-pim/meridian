"""联系人 REST 写入：结构化字段 → raw_vcard → ResourceService.put。"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.errors import InvalidPayloadError, NotFoundError
from meridian.core.ids import new_rest_href, new_uid
from meridian.db.models.resource import DavResource
from meridian.db.types import ChangeSource, CollectionType, ComponentType
from meridian.domain.collections.service import CollectionService
from meridian.domain.contacts.schemas import ContactFields
from meridian.domain.resources.schemas import PutResult, WriteMeta
from meridian.domain.resources.service import ResourceService
from meridian.domain.tags.schemas import extract_hashtags, parse_categories
from meridian.formats.vcard.from_fields import from_fields
from meridian.formats.vcard.parse import parse as parse_vcard
from meridian.formats.vcard.patch import patch
from meridian.formats.vcard.serialize import get_photo as vcard_get_photo
from meridian.formats.vcard.serialize import remove_photo as vcard_remove_photo
from meridian.formats.vcard.serialize import set_photo as vcard_set_photo


class ContactWriteService:
    def __init__(self, resources: ResourceService) -> None:
        self._resources = resources
        self._collections = CollectionService()

    async def create(
        self,
        session: AsyncSession,
        user_id: int,
        addressbook_id: int,
        fields: ContactFields,
        meta: WriteMeta | None = None,
    ) -> PutResult:
        """从结构化字段创建联系人。只 flush，不 commit。"""
        await self._require_addressbook(session, user_id, addressbook_id)
        uid = fields.uid or new_uid()
        raw = from_fields(prepare_contact_fields(fields), uid=uid)
        return await self._resources.put(
            session,
            collection_id=addressbook_id,
            href=new_rest_href(addressbook=True),
            raw_data=raw,
            content_type="text/vcard",
            meta=_write_meta(meta, user_id),
        )

    async def update(
        self,
        session: AsyncSession,
        user_id: int,
        resource_id: int,
        fields: ContactFields,
        meta: WriteMeta | None = None,
    ) -> PutResult:
        """PATCH：只改传入字段，其余从 raw_vcard 保留。只 flush，不 commit。"""
        resource = await self._require_contact(session, user_id, resource_id)
        existing = parse_vcard(resource.raw_data)
        raw = patch(
            resource.raw_data,
            prepare_contact_fields(fields, existing_categories=existing.categories),
        )
        return await self._put_existing(session, resource, raw, _write_meta(meta, user_id))

    async def delete(
        self,
        session: AsyncSession,
        user_id: int,
        resource_id: int,
        meta: WriteMeta | None = None,
    ) -> int:
        """软删除联系人。只 flush，不 commit。"""
        resource = await self._require_contact(session, user_id, resource_id)
        return await self._resources.delete(
            session, resource_id=resource.id, meta=_write_meta(meta, user_id)
        )

    async def set_photo(
        self,
        session: AsyncSession,
        user_id: int,
        resource_id: int,
        data: bytes,
        mime: str,
        meta: WriteMeta | None = None,
    ) -> PutResult:
        """写入内联 PHOTO 并走完整写入管线。只 flush，不 commit。"""
        resource = await self._require_contact(session, user_id, resource_id)
        raw = vcard_set_photo(resource.raw_data, data, mime)
        return await self._put_existing(session, resource, raw, _write_meta(meta, user_id))

    async def delete_photo(
        self,
        session: AsyncSession,
        user_id: int,
        resource_id: int,
        meta: WriteMeta | None = None,
    ) -> PutResult:
        """删除 PHOTO 并走完整写入管线。只 flush，不 commit。"""
        resource = await self._require_contact(session, user_id, resource_id)
        raw = vcard_remove_photo(resource.raw_data)
        return await self._put_existing(session, resource, raw, _write_meta(meta, user_id))

    async def get_photo(
        self, session: AsyncSession, user_id: int, resource_id: int
    ) -> tuple[bytes, str]:
        """读取内联 PHOTO 字节与 MIME。只查询。"""
        resource = await self._require_contact(session, user_id, resource_id)
        return vcard_get_photo(resource.raw_data)

    async def _require_addressbook(
        self, session: AsyncSession, user_id: int, addressbook_id: int
    ) -> None:
        collection = await self._collections.get_owned(session, user_id, addressbook_id)
        if collection.type != CollectionType.ADDRESSBOOK:
            raise InvalidPayloadError("不是通讯录", collection_id=addressbook_id)

    async def _require_contact(
        self, session: AsyncSession, user_id: int, resource_id: int
    ) -> DavResource:
        resource = await self._resources.get_owned(session, user_id, resource_id)
        if resource.component_type != ComponentType.VCARD:
            raise NotFoundError("资源不存在", resource_id=resource_id)
        return resource

    async def _put_existing(
        self,
        session: AsyncSession,
        resource: DavResource,
        raw: bytes,
        meta: WriteMeta,
    ) -> PutResult:
        return await self._resources.put(
            session,
            collection_id=resource.collection_id,
            href=resource.href,
            raw_data=raw,
            content_type=resource.content_type or "text/vcard",
            meta=meta,
        )


def prepare_contact_fields(
    fields: ContactFields,
    *,
    existing_categories: Sequence[str] | None = None,
) -> ContactFields:
    """从 FN/notes 末尾剥 #tag，合并进 CATEGORIES；不把 #tag 写回 FN。"""
    fn = fields.fn
    notes = fields.notes
    hashtags: list[str] = []
    if fn is not None:
        fn, fn_tags = extract_hashtags(fn)
        hashtags.extend(fn_tags)
    if notes is not None:
        notes, note_tags = extract_hashtags(notes)
        hashtags.extend(note_tags)
    explicit = fields.categories is not None or fields.tags is not None
    incoming = [*(fields.categories or []), *(fields.tags or []), *hashtags]
    if not incoming and not explicit:
        return replace(fields, fn=fn, notes=notes)
    source = incoming if explicit else [*(existing_categories or []), *incoming]
    refs = parse_categories(source)
    categories: list[str] | None
    if explicit and not refs:
        categories = []
    elif not refs:
        categories = None
    else:
        categories = [ref.display_name for ref in refs]
    return replace(fields, fn=fn, notes=notes, categories=categories, tags=None)


def _write_meta(meta: WriteMeta | None, user_id: int) -> WriteMeta:
    if meta is None:
        return WriteMeta(source=ChangeSource.REST, actor_id=user_id)
    return meta
