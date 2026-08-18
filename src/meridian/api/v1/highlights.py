"""Highlights 派生事件窗口查询。"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Query, Request

from meridian.api.deps import ApiSession, ApiUser
from meridian.api.pagination import clamp_limit
from meridian.api.schemas import PageOut
from meridian.core.errors import InvalidPayloadError
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import CollectionService
from meridian.domain.events.service import EventService
from meridian.domain.tags.service import TagService

router = APIRouter(prefix="/highlights", tags=["highlights"])


@router.get("", summary="窗口内的派生事件", response_model=PageOut)
async def list_highlights(
    request: Request,
    session: ApiSession,
    user: ApiUser,
    start: datetime = Query(..., description="窗口起点（含）"),
    end: datetime = Query(..., description="窗口终点（不含）"),
    limit: int | None = Query(default=None),
) -> PageOut:
    if end <= start:
        raise InvalidPayloadError("end 必须晚于 start")
    runtime: RuntimeSettings = request.state.runtime
    highlights = await CollectionService().get_by_slug(
        session,
        user.id,
        "calendar",
        runtime.collections.default_highlights_slug,
    )
    events = EventService(runtime)
    occurrences = await events.list_occurrences(
        session,
        [highlights.id],
        start,
        end,
        component_type="VEVENT",
        default_tzid=user.default_tzid,
    )
    cap = clamp_limit(limit)
    sliced = occurrences[:cap]
    tags = TagService()
    resource_ids = [row.resource_id for row in sliced]
    tag_map = await tags.list_for_resources(session, resource_ids)
    items = [
        {
            "resource_id": row.resource_id,
            "collection_id": row.collection_id,
            "recurrence_id": row.recurrence_id,
            "instance_start": row.instance_start.isoformat(),
            "instance_end": row.instance_end.isoformat(),
            "tags": [tag.name for tag in tag_map.get(row.resource_id, [])],
        }
        for row in sliced
    ]
    next_cursor = None
    if len(occurrences) > cap:
        next_cursor = str(sliced[-1].id) if sliced else None
    return PageOut(items=items, next_cursor=next_cursor)
