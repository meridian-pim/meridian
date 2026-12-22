"""日历集合 CRUD。"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from sqlalchemy import and_, select

from meridian.api.deps import (
    ApiSession,
    ApiUser,
    User,
    require_rest_scopes,
    rest_token_scopes,
    rest_write_meta,
)
from meridian.api.schemas.collections import CollectionCreateIn, CollectionOut, CollectionPatchIn
from meridian.api.schemas.common import HiddenOverlaysOut, PageOut
from meridian.api.v1.collections_common import serialize_collections
from meridian.core.errors import InvalidPayloadError, NotFoundError, PreconditionFailedError
from meridian.db.models.calendar_index import CalendarIndex
from meridian.db.models.calendar_overlay import CalendarOverlay
from meridian.db.models.collection import DavCollection
from meridian.db.models.resource import DavResource
from meridian.db.types import CollectionType, OverlayKind, SourceType
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import UNSET, CollectionService
from meridian.domain.overlay.apply import view_etag
from meridian.domain.overlay.service import OverlayService

router = APIRouter(prefix="/calendars", tags=["calendars"])

CalendarDirectoryUser = Annotated[
    User, Depends(require_rest_scopes("host:calendar.read", "host:tasks.read"))
]


def _runtime(request: Request) -> RuntimeSettings:
    runtime: RuntimeSettings = request.state.runtime
    return runtime


def _base_url(request: Request) -> str:
    return _runtime(request).server.dav_base_url


def _pat_can_list_calendar(request: Request, collection: DavCollection) -> bool:
    scopes = rest_token_scopes(request)
    if scopes is None:
        return True
    if collection.slug == _runtime(request).collections.default_highlights_slug:
        return "host:contacts.read" in scopes
    return all(component in {"VEVENT", "VTODO"} for component in collection.supported_components)


async def _out(session: ApiSession, request: Request, user: ApiUser, row: Any) -> CollectionOut:
    items = await serialize_collections(
        session, [row], username=user.username, base_url=_base_url(request)
    )
    return items[0]


@router.get("", summary="列出日历", response_model=PageOut[CollectionOut])
async def list_calendars(
    request: Request, session: ApiSession, user: CalendarDirectoryUser
) -> PageOut[CollectionOut]:
    rows = await CollectionService().list_calendars(session, user.id)
    items = await serialize_collections(
        session,
        [row for row in rows if _pat_can_list_calendar(request, row)],
        username=user.username,
        base_url=_base_url(request),
    )
    return PageOut(items=items, next_cursor=None)


@router.post("", summary="创建日历", response_model=CollectionOut, status_code=201)
async def create_calendar(
    body: CollectionCreateIn,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> CollectionOut:
    runtime = _runtime(request)
    components: list[str] = ["VEVENT", "VTODO"]
    if body.supported_components is not None:
        components = [str(item) for item in body.supported_components]
    row = await CollectionService().create_with_slug(
        session,
        user_id=user.id,
        collection_type="calendar",
        slug=await CollectionService().allocate_slug(session, user.id, "calendar", body.name),
        name=body.name,
        supported_components=components,
        description=body.description,
        color=body.color,
        runtime=runtime,
    )
    return await _out(session, request, user, row)


@router.get(
    "/overlays/hidden", summary="列出当前用户隐藏的覆盖层", response_model=HiddenOverlaysOut
)
async def list_hidden_overlays(
    session: ApiSession, user: ApiUser
) -> dict[str, list[dict[str, Any]]]:
    stmt = (
        select(CalendarOverlay, DavCollection, DavResource, CalendarIndex.summary)
        .join(
            DavCollection,
            and_(
                DavCollection.id == CalendarOverlay.collection_id,
                DavCollection.user_id == user.id,
                DavCollection.deleted_at.is_(None),
            ),
        )
        .outerjoin(
            DavResource,
            and_(
                DavResource.collection_id == CalendarOverlay.collection_id,
                DavResource.uid == CalendarOverlay.uid,
                DavResource.deleted_at.is_(None),
            ),
        )
        .outerjoin(CalendarIndex, CalendarIndex.resource_id == DavResource.id)
        .where(CalendarOverlay.user_id == user.id, CalendarOverlay.kind == "hide")
        .order_by(CalendarOverlay.id)
    )
    rows = (await session.execute(stmt)).all()

    def component_type(collection: DavCollection, resource: DavResource | None) -> str | None:
        if resource is not None:
            candidate = str(resource.component_type)
        elif len(collection.supported_components) == 1:
            candidate = str(collection.supported_components[0])
        else:
            return None
        return candidate if candidate in {"VEVENT", "VTODO"} else None

    return {
        "items": [
            {
                "id": overlay.id,
                "uid": overlay.uid,
                "resource_id": resource.id if resource else None,
                "component_type": component_type(collection, resource),
                "can_restore": (
                    collection.source_type != SourceType.LOCAL
                    and component_type(collection, resource) in {"VEVENT", "VTODO"}
                    and component_type(collection, resource) in collection.supported_components
                ),
                "summary": summary,
                "recurrence_id": overlay.recurrence_id,
                "scope": overlay.scope,
                "range_start": overlay.range_start.isoformat() if overlay.range_start else None,
                "collection_id": collection.id,
                "collection_name": collection.name,
                "collection_color": collection.color,
            }
            for overlay, collection, resource, summary in rows
        ]
    }


@router.delete("/{collection_id}/overlays/add", summary="删除个人新增项", status_code=204)
async def delete_overlay_add(
    collection_id: int,
    session: ApiSession,
    user: ApiUser,
    uid: Annotated[str, Query(min_length=1)],
    if_match: Annotated[str, Header(alias="If-Match")],
) -> Response:
    """只删除指定集合的 ADD，避免同 UID 原文被通用删除入口选中。"""
    collection = await CollectionService().get_owned(session, user.id, collection_id)
    if collection.type != CollectionType.CALENDAR or collection.source_type == SourceType.LOCAL:
        raise NotFoundError("个人新增项不存在")
    overlay = OverlayService()
    await overlay.lock_collection(session, user.id, collection_id)
    view = await overlay.view_for_uid(session, user.id, collection_id, uid)
    add = next((row for row in view.rows if row.kind == OverlayKind.ADD), None)
    if add is None:
        raise NotFoundError("个人新增项不存在")
    current_etag = view_etag(None, view.revision)
    if if_match != current_etag:
        raise PreconditionFailedError("etag 不匹配", expected=current_etag)
    await overlay.clear(
        session,
        user.id,
        collection_id=collection_id,
        uid=uid,
        add_only=True,
        component_type=str(add.patch.get("component_type") or "VEVENT"),
    )
    return Response(status_code=204)


@router.get("/{collection_id}", summary="日历详情", response_model=CollectionOut)
async def get_calendar(
    collection_id: int, request: Request, session: ApiSession, user: CalendarDirectoryUser
) -> CollectionOut:
    row = await CollectionService().get_owned(session, user.id, collection_id)
    if row.type != "calendar" or not _pat_can_list_calendar(request, row):
        raise NotFoundError("集合不存在", collection_id=collection_id)
    return await _out(session, request, user, row)


@router.patch("/{collection_id}", summary="改名 / 改色", response_model=CollectionOut)
async def patch_calendar(
    collection_id: int,
    body: CollectionPatchIn,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> CollectionOut:
    row = await CollectionService().get_owned(session, user.id, collection_id)
    if row.type != "calendar":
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
        calendar_timezone=fields.get("calendar_timezone", UNSET),
    )
    return await _out(session, request, user, updated)


@router.delete("/{collection_id}", summary="删除日历", status_code=204)
async def delete_calendar(
    collection_id: int,
    request: Request,
    response: Response,
    session: ApiSession,
    user: ApiUser,
    force: bool = Query(default=False, description="删除插件只读日历时需确认"),
) -> Response:
    row = await CollectionService().get_owned(session, user.id, collection_id)
    if row.type != "calendar":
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
