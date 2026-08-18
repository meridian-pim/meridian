"""资源历史版本与回滚。"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Request

from meridian.api.deps import ApiSession, ApiUser, rest_write_meta
from meridian.api.v1.typed_resources import load_typed_resource
from meridian.core.errors import NotFoundError
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.history.diff import structured_diff
from meridian.domain.history.service import HistoryService
from meridian.domain.resources.service import ResourceService
from meridian.formats.ical.parse import parse as parse_ical
from meridian.formats.vcard.parse import parse as parse_vcard

router = APIRouter(prefix="/history", tags=["history"])


def _version_out(row: Any, *, parsed: dict[str, Any] | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {
        "version": row.version_no,
        "change_type": row.change_type,
        "source": row.source,
        "actor_type": row.actor_type,
        "actor_id": row.actor_id,
        "client_info": row.client_info,
        "etag": row.etag,
        "restored_from": row.restored_from,
        "created_at": row.created_at.isoformat() if row.created_at is not None else None,
        "raw_data": row.raw_data,
    }
    if parsed is not None:
        body["parsed"] = parsed
    return body


async def _parse_raw(raw: str | None, component_type: str) -> dict[str, Any] | None:
    if raw is None:
        return None
    if component_type == "VCARD":
        contact = await asyncio.to_thread(parse_vcard, raw)
        return {
            "uid": contact.uid,
            "fn": contact.fn,
            "organization": contact.organization,
            "categories": list(contact.categories),
        }
    parsed = await asyncio.to_thread(parse_ical, raw)
    return {
        "uid": parsed.uid,
        "component_type": parsed.component_type,
        "summary": parsed.summary,
        "description": parsed.description,
        "location": parsed.location,
        "status": parsed.status,
        "categories": list(parsed.categories),
        "rrule": parsed.rrule,
    }


@router.get("/{kind}/{resource_id}", summary="版本列表")
async def list_history(
    kind: str,
    resource_id: str,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> dict[str, Any]:
    resource = await load_typed_resource(
        session, request, user, kind, resource_id, include_deleted=True
    )
    versions = await HistoryService().list_for_user(session, user.id, resource.id)
    return {"items": [_version_out(row) for row in versions], "next_cursor": None}


@router.get("/{kind}/{resource_id}/{version_no}", summary="单个版本")
async def get_history_version(
    kind: str,
    resource_id: str,
    version_no: int,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> dict[str, Any]:
    resource = await load_typed_resource(
        session, request, user, kind, resource_id, include_deleted=True
    )
    history = HistoryService()
    await history.list_for_user(session, user.id, resource.id)
    version = await history.get_version(session, resource.id, version_no)
    parsed = await _parse_raw(version.raw_data, resource.component_type)
    previous = None
    if version_no > 1:
        try:
            previous = await history.get_version(session, resource.id, version_no - 1)
        except NotFoundError:
            previous = None
    diff: list[dict[str, str | None]] = []
    if previous is not None and previous.raw_data and version.raw_data:
        diff = structured_diff(previous.raw_data, version.raw_data, kind)
    body = _version_out(version, parsed=parsed)
    body["diff"] = diff
    return body


@router.post("/{kind}/{resource_id}/{version_no}/restore", summary="回滚到指定版本")
async def restore_history_version(
    kind: str,
    resource_id: str,
    version_no: int,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> dict[str, Any]:
    resource = await load_typed_resource(
        session, request, user, kind, resource_id, include_deleted=True
    )
    runtime: RuntimeSettings = request.state.runtime
    result = await ResourceService(runtime).restore(
        session,
        resource_id=resource.id,
        version_no=version_no,
        meta=rest_write_meta(request, user),
    )
    return {
        "id": result.resource_id,
        "href": result.href,
        "etag": result.etag,
        "uid": result.uid,
    }
