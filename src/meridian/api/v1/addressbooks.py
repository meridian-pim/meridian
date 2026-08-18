"""通讯录集合 CRUD。"""

from __future__ import annotations

from fastapi import APIRouter, Request, Response

from meridian.api.deps import ApiSession, ApiUser, rest_write_meta
from meridian.api.schemas import CollectionCreateIn, CollectionOut, CollectionPatchIn, PageOut
from meridian.api.v1.collections_common import collection_out
from meridian.core.errors import InvalidPayloadError, NotFoundError
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import UNSET, CollectionService

router = APIRouter(prefix="/addressbooks", tags=["addressbooks"])


def _runtime(request: Request) -> RuntimeSettings:
    runtime: RuntimeSettings = request.state.runtime
    return runtime


@router.get("", summary="列出通讯录", response_model=PageOut)
async def list_addressbooks(session: ApiSession, user: ApiUser) -> PageOut:
    rows = await CollectionService().list_addressbooks(session, user.id)
    return PageOut(items=[collection_out(row) for row in rows], next_cursor=None)


@router.post("", summary="创建通讯录", response_model=CollectionOut, status_code=201)
async def create_addressbook(
    body: CollectionCreateIn,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> CollectionOut:
    runtime = _runtime(request)
    row = await CollectionService().create_with_slug(
        session,
        user_id=user.id,
        collection_type="addressbook",
        slug=await CollectionService().allocate_slug(session, user.id, "addressbook", body.name),
        name=body.name,
        supported_components=body.supported_components or ["VCARD"],
        description=body.description,
        color=body.color,
        runtime=runtime,
    )
    return collection_out(row)


@router.get("/{collection_id}", summary="通讯录详情", response_model=CollectionOut)
async def get_addressbook(collection_id: int, session: ApiSession, user: ApiUser) -> CollectionOut:
    row = await CollectionService().get_owned(session, user.id, collection_id)
    if row.type != "addressbook":
        raise NotFoundError("集合不存在", collection_id=collection_id)
    return collection_out(row)


@router.patch("/{collection_id}", summary="改名 / 改色", response_model=CollectionOut)
async def patch_addressbook(
    collection_id: int,
    body: CollectionPatchIn,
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
    return collection_out(updated)


@router.delete("/{collection_id}", summary="删除通讯录", status_code=204)
async def delete_addressbook(
    collection_id: int,
    request: Request,
    response: Response,
    session: ApiSession,
    user: ApiUser,
) -> Response:
    row = await CollectionService().get_owned(session, user.id, collection_id)
    if row.type != "addressbook":
        raise NotFoundError("集合不存在", collection_id=collection_id)
    await CollectionService().soft_delete(
        session,
        collection_id,
        runtime=_runtime(request),
        meta=rest_write_meta(request, user),
    )
    response.status_code = 204
    return response
