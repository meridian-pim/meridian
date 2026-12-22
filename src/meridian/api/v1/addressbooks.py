"""通讯录集合 CRUD。"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response

from meridian.api.deps import ApiSession, ApiUser, User, require_rest_scopes, rest_write_meta
from meridian.api.schemas.collections import CollectionCreateIn, CollectionOut, CollectionPatchIn
from meridian.api.schemas.common import PageOut
from meridian.api.v1.collections_common import serialize_collections
from meridian.core.errors import InvalidPayloadError, NotFoundError
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import UNSET, CollectionService

router = APIRouter(prefix="/addressbooks", tags=["addressbooks"])

AddressbookReadUser = Annotated[User, Depends(require_rest_scopes("host:contacts.read"))]


def _runtime(request: Request) -> RuntimeSettings:
    runtime: RuntimeSettings = request.state.runtime
    return runtime


def _base_url(request: Request) -> str:
    return _runtime(request).server.dav_base_url


async def _out(session: ApiSession, request: Request, user: ApiUser, row: Any) -> CollectionOut:
    items = await serialize_collections(
        session, [row], username=user.username, base_url=_base_url(request)
    )
    return items[0]


@router.get("", summary="列出通讯录", response_model=PageOut[CollectionOut])
async def list_addressbooks(
    request: Request, session: ApiSession, user: AddressbookReadUser
) -> PageOut[CollectionOut]:
    rows = await CollectionService().list_addressbooks(session, user.id)
    items = await serialize_collections(
        session, rows, username=user.username, base_url=_base_url(request)
    )
    return PageOut(items=items, next_cursor=None)


@router.post("", summary="创建通讯录", response_model=CollectionOut, status_code=201)
async def create_addressbook(
    body: CollectionCreateIn,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> CollectionOut:
    runtime = _runtime(request)
    components: list[str] = ["VCARD"]
    if body.supported_components is not None:
        components = [str(item) for item in body.supported_components]
    row = await CollectionService().create_with_slug(
        session,
        user_id=user.id,
        collection_type="addressbook",
        slug=await CollectionService().allocate_slug(session, user.id, "addressbook", body.name),
        name=body.name,
        supported_components=components,
        description=body.description,
        color=body.color,
        runtime=runtime,
    )
    return await _out(session, request, user, row)


@router.get("/{collection_id}", summary="通讯录详情", response_model=CollectionOut)
async def get_addressbook(
    collection_id: int, request: Request, session: ApiSession, user: AddressbookReadUser
) -> CollectionOut:
    row = await CollectionService().get_owned(session, user.id, collection_id)
    if row.type != "addressbook":
        raise NotFoundError("集合不存在", collection_id=collection_id)
    return await _out(session, request, user, row)


@router.patch("/{collection_id}", summary="改名 / 改色", response_model=CollectionOut)
async def patch_addressbook(
    collection_id: int,
    body: CollectionPatchIn,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> CollectionOut:
    row = await CollectionService().get_owned(session, user.id, collection_id)
    if row.type != "addressbook":
        raise NotFoundError("集合不存在", collection_id=collection_id)
    fields = body.model_dump(exclude_unset=True)
    if not fields:
        raise InvalidPayloadError("没有可更新的字段")
    updated = await CollectionService().update(
        session,
        collection_id,
        name=fields.get("name", UNSET),
        description=fields.get("description", UNSET),
        color=fields.get("color", UNSET),
        display_order=fields.get("display_order", UNSET),
    )
    return await _out(session, request, user, updated)


@router.delete("/{collection_id}", summary="删除通讯录", status_code=204)
async def delete_addressbook(
    collection_id: int,
    request: Request,
    response: Response,
    session: ApiSession,
    user: ApiUser,
    force: bool = Query(default=False, description="删除插件只读通讯录时需确认"),
) -> Response:
    row = await CollectionService().get_owned(session, user.id, collection_id)
    if row.type != "addressbook":
        raise NotFoundError("集合不存在", collection_id=collection_id)
    await CollectionService().soft_delete(
        session,
        collection_id,
        runtime=_runtime(request),
        meta=rest_write_meta(request, user),
        force=force,
    )
    response.status_code = 204
    return response
