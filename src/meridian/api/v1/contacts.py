"""联系人 CRUD 与 PHOTO。"""

from __future__ import annotations

import asyncio
from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import select
from starlette.datastructures import UploadFile

from meridian.api.deps import (
    ApiSession,
    User,
    require_rest_scopes,
    resource_service,
    rest_write_meta,
)
from meridian.api.pagination import clamp_limit, decode_cursor, encode_cursor
from meridian.api.schemas.common import PageOut
from meridian.api.schemas.contacts import (
    ContactAddressIn,
    ContactCreateIn,
    ContactDateIn,
    ContactDateKind,
    ContactListItemOut,
    ContactOut,
    ContactPatchIn,
    ContactPhotoWriteOut,
    ContactValueIn,
    ContactWriteOut,
    UnstructuredPropertyOut,
)
from meridian.api.v1.typed_resources import filter_pat_resources, load_typed_resource
from meridian.core.errors import InvalidPayloadError, NotFoundError
from meridian.db.models.contact_index import ContactEmail, ContactPhone
from meridian.domain.collections.service import CollectionService
from meridian.domain.contacts.schemas import (
    ContactAddressFields,
    ContactDateFields,
    ContactFields,
    ContactValue,
)
from meridian.domain.contacts.service import ContactService
from meridian.domain.contacts.write import ContactWriteService
from meridian.domain.tags.schemas import normalize_tag_name
from meridian.domain.tags.service import TagService
from meridian.formats.vcard.parse import parse as parse_vcard
from meridian.formats.vcard.parse import unstructured_properties

router = APIRouter(prefix="/contacts", tags=["contacts"])

ContactReadUser = Annotated[User, Depends(require_rest_scopes("host:contacts.read"))]
ContactWriteUser = Annotated[User, Depends(require_rest_scopes("host:contacts.write"))]
ContactDeleteUser = Annotated[User, Depends(require_rest_scopes("host:contacts.delete"))]

_PHOTO_MIME = {
    "image/jpeg": "image/jpeg",
    "image/jpg": "image/jpeg",
    "image/png": "image/png",
    "image/webp": "image/webp",
}
_PHOTO_GET_RESPONSES: dict[int | str, dict[str, Any]] = {
    200: {
        "description": "PHOTO 原始字节（image/jpeg、image/png 或 image/webp）",
        "content": {
            "image/jpeg": {"schema": {"type": "string", "format": "binary"}},
            "image/png": {"schema": {"type": "string", "format": "binary"}},
            "image/webp": {"schema": {"type": "string", "format": "binary"}},
        },
    },
}
_CONTACT_FIELD_NAMES = (
    "fn",
    "family_name",
    "given_name",
    "additional",
    "prefix",
    "suffix",
    "nickname",
    "organization",
    "job_title",
    "notes",
    "emails",
    "phones",
    "addresses",
    "dates",
    "categories",
    "tags",
    "custom_fields",
    "uid",
)


def _writer(request: Request) -> ContactWriteService:
    return ContactWriteService(resource_service(request))


def _write_out(result: Any) -> ContactWriteOut:
    return ContactWriteOut(
        id=result.resource_id,
        href=result.href,
        etag=result.etag,
        uid=result.uid,
    )


def _contact_fields(payload: dict[str, Any]) -> ContactFields:
    kwargs: dict[str, Any] = {}
    for name in _CONTACT_FIELD_NAMES:
        if name not in payload:
            continue
        value = payload[name]
        if name in {"emails", "phones"} and value is not None:
            kwargs[name] = [
                ContactValue(
                    value=item["value"],
                    label=item.get("label"),
                    preferred=bool(item.get("preferred", False)),
                )
                for item in value
            ]
        elif name == "addresses" and value is not None:
            kwargs[name] = [
                ContactAddressFields(
                    label=item.get("label"),
                    street=item.get("street"),
                    locality=item.get("locality"),
                    region=item.get("region"),
                    postal_code=item.get("postal_code"),
                    country=item.get("country"),
                    formatted=item.get("formatted"),
                )
                for item in value
            ]
        elif name == "dates" and value is not None:
            kwargs[name] = [
                ContactDateFields(
                    kind=item["kind"],
                    month=item["month"],
                    day=item["day"],
                    year=item.get("year"),
                    label=item.get("label"),
                )
                for item in value
            ]
        else:
            kwargs[name] = value
    return ContactFields(**kwargs)


def _keyset(row: Any) -> tuple[str, int]:
    return (row.sort_name or "", row.resource_id)


def _cursor_key(payload: dict[str, Any] | None) -> tuple[str, int] | None:
    if payload is None:
        return None
    sort_name = payload.get("sort_name")
    resource_id = payload.get("resource_id")
    if not isinstance(sort_name, str) or not isinstance(resource_id, int):
        raise InvalidPayloadError("非法 cursor")
    return (sort_name, resource_id)


def _list_item(
    row: Any,
    *,
    tags: list[str] | None = None,
    email: str | None = None,
    phone: str | None = None,
) -> ContactListItemOut:
    return ContactListItemOut(
        id=row.resource_id,
        display_name=row.display_name,
        sort_name=row.sort_name,
        organization=row.organization,
        nickname=row.nickname,
        notes=row.notes,
        job_title=row.job_title,
        email=email,
        phone=phone,
        tags=tags or [],
        has_photo=row.has_photo,
        photo_hash=row.photo_hash,
        collection_id=row.collection_id,
    )


async def _preferred_channels(
    session: Any, resource_ids: list[int]
) -> tuple[dict[int, str], dict[int, str]]:
    if not resource_ids:
        return {}, {}
    emails: dict[int, str] = {}
    email_stmt = (
        select(ContactEmail.resource_id, ContactEmail.value)
        .where(ContactEmail.resource_id.in_(resource_ids))
        .order_by(
            ContactEmail.resource_id,
            ContactEmail.is_preferred.desc(),
            ContactEmail.position,
        )
    )
    for resource_id, value in (await session.execute(email_stmt)).all():
        rid = int(resource_id)
        if rid not in emails:
            emails[rid] = value
    phones: dict[int, str] = {}
    phone_stmt = (
        select(ContactPhone.resource_id, ContactPhone.value)
        .where(ContactPhone.resource_id.in_(resource_ids))
        .order_by(
            ContactPhone.resource_id,
            ContactPhone.is_preferred.desc(),
            ContactPhone.position,
        )
    )
    for resource_id, value in (await session.execute(phone_stmt)).all():
        rid = int(resource_id)
        if rid not in phones:
            phones[rid] = value
    return emails, phones


def _channels(items: list[Any]) -> list[ContactValueIn]:
    return [
        ContactValueIn(value=item.value, label=item.label, preferred=item.preferred)
        for item in items
    ]


def _addresses(items: list[Any]) -> list[ContactAddressIn]:
    return [
        ContactAddressIn(
            label=item.label,
            street=item.street,
            locality=item.locality,
            region=item.region,
            postal_code=item.postal_code,
            country=item.country,
            formatted=item.formatted,
        )
        for item in items
    ]


def _dates(items: list[Any]) -> list[ContactDateIn]:
    return [
        ContactDateIn(
            kind=cast(ContactDateKind, item.kind),
            month=item.month,
            day=item.day,
            year=item.year,
            label=item.label,
        )
        for item in items
    ]


def _normalize_photo_mime(mime: str) -> str:
    mapped = _PHOTO_MIME.get(mime.strip().casefold())
    if mapped is None:
        raise InvalidPayloadError("不支持的照片类型", content_type=mime)
    return mapped


async def _read_photo(request: Request) -> tuple[bytes, str]:
    header = request.headers.get("content-type") or ""
    mime = header.split(";", 1)[0].strip().casefold()
    if mime.startswith("multipart/"):
        form = await request.form()
        upload = form.get("file") or form.get("photo")
        if not isinstance(upload, UploadFile):
            raise InvalidPayloadError("缺少照片文件")
        data = await upload.read()
        declared = (upload.content_type or "").split(";", 1)[0].strip()
        return data, _normalize_photo_mime(declared)
    data = await request.body()
    return data, _normalize_photo_mime(mime)


async def _addressbook_ids(session: Any, user_id: int, requested: list[int] | None) -> list[int]:
    owned = await CollectionService().list_addressbooks(session, user_id)
    owned_ids = {row.id for row in owned}
    if not requested:
        return [row.id for row in owned]
    unknown = next(
        (collection_id for collection_id in requested if collection_id not in owned_ids), None
    )
    if unknown is not None:
        raise NotFoundError("集合不存在", collection_id=unknown)
    return list(dict.fromkeys(requested))


@router.get("", summary="列出联系人", response_model=PageOut[ContactListItemOut])
async def list_contacts(
    request: Request,
    session: ApiSession,
    user: ContactReadUser,
    addressbooks: list[int] | None = Query(default=None),
    q: str | None = Query(default=None),
    tags_any: list[str] | None = Query(default=None),
    limit: int | None = Query(default=None),
    cursor: str | None = Query(default=None),
) -> PageOut[ContactListItemOut]:
    collection_ids = await _addressbook_ids(session, user.id, addressbooks)
    contacts = ContactService()
    rows: list[Any] = []
    for collection_id in collection_ids:
        if q:
            rows.extend(await contacts.search(session, collection_id, q))
        else:
            rows.extend(await contacts.list_for_collection(session, collection_id))
    rows = await filter_pat_resources(request, session, user.id, rows, "VCARD")
    wanted_tags = {normalize_tag_name(tag) for tag in (tags_any or []) if tag.strip()}
    if wanted_tags and rows:
        tag_map = await TagService().list_for_resources(
            session,
            list(dict.fromkeys(int(row.resource_id) for row in rows)),
        )
        rows = [
            row
            for row in rows
            if wanted_tags & {tag.name for tag in tag_map.get(int(row.resource_id), [])}
        ]
    rows.sort(key=_keyset)
    key = _cursor_key(decode_cursor(cursor))
    if key is not None:
        rows = [row for row in rows if _keyset(row) > key]
    page_size = clamp_limit(limit)
    page = rows[:page_size]
    next_cursor = None
    if len(rows) > page_size and page:
        last = page[-1]
        next_cursor = encode_cursor(
            {"sort_name": last.sort_name or "", "resource_id": last.resource_id}
        )
    page_ids = [int(row.resource_id) for row in page]
    tag_map = await TagService().list_for_resources(session, page_ids) if page_ids else {}
    email_map, phone_map = await _preferred_channels(session, page_ids)
    return PageOut(
        items=[
            _list_item(
                row,
                tags=[tag.name for tag in tag_map.get(int(row.resource_id), [])],
                email=email_map.get(int(row.resource_id)),
                phone=phone_map.get(int(row.resource_id)),
            )
            for row in page
        ],
        next_cursor=next_cursor,
    )


@router.post("", summary="创建联系人", response_model=ContactWriteOut, status_code=201)
async def create_contact(
    body: ContactCreateIn,
    request: Request,
    session: ApiSession,
    user: ContactWriteUser,
) -> ContactWriteOut:
    payload = body.model_dump(exclude_unset=True)
    addressbook_id = payload.pop("addressbook_id")
    result = await _writer(request).create(
        session,
        user.id,
        addressbook_id,
        _contact_fields(payload),
        rest_write_meta(request, user),
    )
    return _write_out(result)


@router.get("/{resource_id}", summary="联系人详情", response_model=ContactOut)
async def get_contact(
    resource_id: str,
    request: Request,
    session: ApiSession,
    user: ContactReadUser,
) -> ContactOut:
    resource = await load_typed_resource(session, request, user, "contact", resource_id)
    index = await ContactService().get(session, resource.id)
    parsed = await asyncio.to_thread(parse_vcard, resource.raw_data)
    extra = unstructured_properties(parsed)
    return ContactOut(
        id=resource.id,
        uid=resource.uid or parsed.uid,
        href=resource.href,
        etag=resource.etag,
        collection_id=resource.collection_id,
        display_name=None if index is None else index.display_name,
        sort_name=None if index is None else index.sort_name,
        has_photo=parsed.has_photo if index is None else index.has_photo,
        fn=parsed.fn,
        family_name=parsed.family_name,
        given_name=parsed.given_name,
        additional=parsed.additional_name,
        prefix=parsed.name_prefix,
        suffix=parsed.name_suffix,
        nickname=parsed.nickname,
        organization=parsed.organization,
        job_title=parsed.job_title,
        notes=parsed.notes,
        emails=_channels(parsed.emails),
        phones=_channels(parsed.phones),
        addresses=_addresses(parsed.addresses),
        dates=_dates(parsed.dates),
        categories=list(parsed.categories),
        custom_fields=dict(parsed.custom_fields),
        raw_data=resource.raw_data,
        unstructured_properties=[
            UnstructuredPropertyOut(
                name=item.name,
                value=item.value,
                params=dict(item.params),
                group=item.group,
            )
            for item in extra
        ],
    )


@router.patch("/{resource_id}", summary="更新联系人", response_model=ContactWriteOut)
async def patch_contact(
    resource_id: str,
    body: ContactPatchIn,
    request: Request,
    session: ApiSession,
    user: ContactWriteUser,
) -> ContactWriteOut:
    payload = body.model_dump(exclude_unset=True)
    if not payload:
        raise InvalidPayloadError("没有可更新的字段")
    resource = await load_typed_resource(
        session, request, user, "contact", resource_id, for_write=True
    )
    result = await _writer(request).update(
        session,
        user.id,
        resource.id,
        _contact_fields(payload),
        rest_write_meta(request, user),
    )
    return _write_out(result)


@router.delete("/{resource_id}", summary="删除联系人", status_code=204)
async def delete_contact(
    resource_id: str,
    request: Request,
    response: Response,
    session: ApiSession,
    user: ContactDeleteUser,
) -> Response:
    resource = await load_typed_resource(
        session, request, user, "contact", resource_id, for_write=True
    )
    await _writer(request).delete(session, user.id, resource.id, rest_write_meta(request, user))
    response.status_code = 204
    return response


@router.get(
    "/{resource_id}/photo",
    summary="读取照片",
    response_class=Response,
    responses=_PHOTO_GET_RESPONSES,
)
async def get_photo(
    resource_id: str,
    request: Request,
    session: ApiSession,
    user: ContactReadUser,
) -> Response:
    resource = await load_typed_resource(session, request, user, "contact", resource_id)
    data, mime = await _writer(request).get_photo(session, user.id, resource.id)
    return Response(content=data, media_type=mime)


@router.put(
    "/{resource_id}/photo",
    summary="写入照片",
    response_model=ContactPhotoWriteOut,
)
async def put_photo(
    resource_id: str,
    request: Request,
    session: ApiSession,
    user: ContactWriteUser,
) -> ContactPhotoWriteOut:
    resource = await load_typed_resource(
        session, request, user, "contact", resource_id, for_write=True
    )
    data, mime = await _read_photo(request)
    if not data:
        raise InvalidPayloadError("照片内容不能为空")
    result = await _writer(request).set_photo(
        session,
        user.id,
        resource.id,
        data,
        mime,
        rest_write_meta(request, user),
    )
    return ContactPhotoWriteOut(etag=result.etag)


@router.delete("/{resource_id}/photo", summary="删除照片", status_code=204)
async def delete_photo(
    resource_id: str,
    request: Request,
    response: Response,
    session: ApiSession,
    user: ContactDeleteUser,
) -> Response:
    resource = await load_typed_resource(
        session, request, user, "contact", resource_id, for_write=True
    )
    await _writer(request).delete_photo(
        session, user.id, resource.id, rest_write_meta(request, user)
    )
    response.status_code = 204
    return response
