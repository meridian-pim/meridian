"""资源历史版本与回滚。"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Request

from meridian.api.deps import ApiSession, ApiUser, rest_write_meta
from meridian.api.schemas.common import PageOut
from meridian.api.schemas.misc import (
    HistoryDiffHunkOut,
    HistoryIcalParsedOut,
    HistoryVcardParsedOut,
    HistoryVersionDetailOut,
    HistoryVersionOut,
    ResourceAckOut,
)
from meridian.api.v1.typed_resources import load_typed_resource
from meridian.core.errors import NotFoundError
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.history.diff import structured_diff
from meridian.domain.history.service import HistoryService
from meridian.domain.resources.service import ResourceService
from meridian.formats.ical.parse import parse as parse_ical
from meridian.formats.vcard.parse import parse as parse_vcard

router = APIRouter(prefix="/history", tags=["history"])

type _ParsedOut = HistoryIcalParsedOut | HistoryVcardParsedOut


def _version_out(row: Any) -> HistoryVersionOut:
    return HistoryVersionOut.model_validate(
        {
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
    )


async def _parse_raw(raw: str | None, component_type: str) -> _ParsedOut | None:
    if raw is None:
        return None
    if component_type == "VCARD":
        contact = await asyncio.to_thread(parse_vcard, raw)
        return HistoryVcardParsedOut(
            uid=contact.uid,
            fn=contact.fn,
            organization=contact.organization,
            categories=list(contact.categories),
        )
    parsed = await asyncio.to_thread(parse_ical, raw)
    return HistoryIcalParsedOut.model_validate(
        {
            "uid": parsed.uid,
            "component_type": parsed.component_type,
            "summary": parsed.summary,
            "description": parsed.description,
            "location": parsed.location,
            "status": parsed.status,
            "categories": list(parsed.categories),
            "rrule": parsed.rrule,
        }
    )


@router.get(
    "/{kind}/{resource_id}",
    summary="版本列表",
    response_model=PageOut[HistoryVersionOut],
)
async def list_history(
    kind: str,
    resource_id: str,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> PageOut[HistoryVersionOut]:
    resource = await load_typed_resource(
        session, request, user, kind, resource_id, include_deleted=True
    )
    versions = await HistoryService().list_for_user(session, user.id, resource.id)
    return PageOut(items=[_version_out(row) for row in versions], next_cursor=None)


@router.get(
    "/{kind}/{resource_id}/{version_no}",
    summary="单个版本",
    response_model=HistoryVersionDetailOut,
)
async def get_history_version(
    kind: str,
    resource_id: str,
    version_no: int,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> HistoryVersionDetailOut:
    resource = await load_typed_resource(
        session, request, user, kind, resource_id, include_deleted=True
    )
    history = HistoryService()
    versions = await history.list_for_user(session, user.id, resource.id)
    version = next((row for row in versions if row.version_no == version_no), None)
    if version is None:
        raise NotFoundError("版本不存在", resource_id=resource.id, version_no=version_no)
    parsed = await _parse_raw(version.raw_data, resource.component_type)
    previous = next(
        (row for row in reversed(versions) if row.version_no < version_no and row.raw_data),
        None,
    )
    diff: list[HistoryDiffHunkOut] = []
    if previous is not None and previous.raw_data and version.raw_data:
        diff = [
            HistoryDiffHunkOut.model_validate(hunk)
            for hunk in structured_diff(previous.raw_data, version.raw_data, kind)
        ]
    summary = _version_out(version)
    return HistoryVersionDetailOut.model_validate(
        {**summary.model_dump(), "parsed": parsed, "diff": diff}
    )


@router.post(
    "/{kind}/{resource_id}/{version_no}/restore",
    summary="回滚到指定版本",
    response_model=ResourceAckOut,
)
async def restore_history_version(
    kind: str,
    resource_id: str,
    version_no: int,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> ResourceAckOut:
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
    return ResourceAckOut(
        id=result.resource_id,
        href=result.href,
        etag=result.etag,
        uid=result.uid,
    )
