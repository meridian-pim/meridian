"""回收站列表与恢复。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request

from meridian.api.deps import ApiSession, ApiUser, rest_write_meta
from meridian.api.pagination import clamp_limit
from meridian.api.schemas import PageOut
from meridian.api.v1.typed_resources import load_typed_resource
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.trash.service import TrashService

router = APIRouter(prefix="/trash", tags=["trash"])

_COMPONENT_TO_TYPE = {
    "VEVENT": "event",
    "VTODO": "task",
    "VCARD": "contact",
}


def _item(row: Any) -> dict[str, Any]:
    return {
        "id": row.id,
        "type": _COMPONENT_TO_TYPE.get(row.component_type, row.component_type),
        "uid": row.uid,
        "href": row.href,
        "collection_id": row.collection_id,
        "deleted_at": row.deleted_at.isoformat() if row.deleted_at is not None else None,
        "etag": row.etag,
    }


@router.get("", summary="回收站", response_model=PageOut)
async def list_trash(
    request: Request,
    session: ApiSession,
    user: ApiUser,
    type: str | None = Query(default=None),
    limit: int | None = Query(default=None),
    cursor: str | None = Query(default=None),
) -> PageOut:
    runtime: RuntimeSettings = request.state.runtime
    page = await TrashService(runtime).list(
        session,
        user.id,
        type=type,
        limit=clamp_limit(limit),
        cursor=cursor,
    )
    return PageOut(items=[_item(row) for row in page.items], next_cursor=page.next_cursor)


@router.post("/{kind}/{resource_id}/restore", summary="从回收站恢复")
async def restore_trashed(
    kind: str,
    resource_id: str,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> dict[str, Any]:
    resource = await load_typed_resource(
        session, request, user, kind, resource_id, include_deleted=True
    )
    runtime: RuntimeSettings = request.state.runtime
    result = await TrashService(runtime).restore(
        session,
        user.id,
        resource.id,
        rest_write_meta(request, user),
    )
    return {
        "id": result.resource_id,
        "href": result.href,
        "etag": result.etag,
        "uid": result.uid,
    }
