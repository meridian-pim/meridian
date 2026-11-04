"""Highlights 派生事件窗口查询。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Query, Request

from meridian.api.deps import ApiSession, ApiUser
from meridian.api.pagination import clamp_limit, decode_cursor, encode_cursor
from meridian.api.schemas.common import PageOut
from meridian.api.schemas.misc import (
    HighlightOccurrenceOut,
    HighlightSettingsIn,
    HighlightSettingsOut,
)
from meridian.core.errors import InvalidPayloadError
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import CollectionService
from meridian.domain.events.service import EventService
from meridian.domain.highlights.service import HighlightsService
from meridian.domain.tags.service import TagService

router = APIRouter(prefix="/highlights", tags=["highlights"])


def _occ_key(row: Any) -> tuple[datetime, int, str]:
    return (row.instance_start, int(row.resource_id), row.recurrence_id or "")


@router.get("/settings", summary="读取当前用户的 Highlights 设置")
async def get_highlights_settings(
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> HighlightSettingsOut:
    """返回当前用户的日期窗口、事件模板和可用变量。"""
    runtime: RuntimeSettings = request.state.runtime
    settings = await HighlightsService(runtime).get_user_settings(session, user.id)
    return HighlightSettingsOut.model_validate(settings)


@router.put("/settings", summary="保存当前用户的 Highlights 设置")
async def update_highlights_settings(
    body: HighlightSettingsIn,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> HighlightSettingsOut:
    """保存当前用户的日期窗口与标题/详情模板，并排入日历重算任务。"""
    runtime: RuntimeSettings = request.state.runtime
    settings = await HighlightsService(runtime).update_user_settings(
        session,
        user.id,
        body.model_dump(),
    )
    return HighlightSettingsOut.model_validate(settings)


@router.get(
    "",
    summary="窗口内的派生事件",
    response_model=PageOut[HighlightOccurrenceOut],
)
async def list_highlights(
    request: Request,
    session: ApiSession,
    user: ApiUser,
    start: datetime = Query(..., description="窗口起点（含）"),
    end: datetime = Query(..., description="窗口终点（不含）"),
    limit: int | None = Query(default=None),
    cursor: str | None = Query(default=None),
) -> PageOut[HighlightOccurrenceOut]:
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
    occurrences = sorted(occurrences, key=_occ_key)
    decoded = decode_cursor(cursor)
    if decoded is not None:
        try:
            mark = (
                datetime.fromisoformat(str(decoded["t"])),
                int(decoded["r"]),
                str(decoded.get("i") or ""),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise InvalidPayloadError("非法 cursor") from exc
        occurrences = [row for row in occurrences if _occ_key(row) > mark]
    cap = clamp_limit(limit)
    extra = occurrences[: cap + 1]
    page = extra[:cap] if len(extra) > cap else extra
    next_cursor = None
    if len(extra) > cap and page:
        last = page[-1]
        next_cursor = encode_cursor(
            {
                "t": last.instance_start.isoformat(),
                "r": last.resource_id,
                "i": last.recurrence_id or "",
            }
        )
    tags = TagService()
    resource_ids = [row.resource_id for row in page]
    tag_map = await tags.list_for_resources(session, resource_ids)
    items = [
        HighlightOccurrenceOut(
            resource_id=row.resource_id,
            collection_id=row.collection_id,
            recurrence_id=row.recurrence_id,
            instance_start=row.instance_start.isoformat(),
            instance_end=row.instance_end.isoformat(),
            tags=[tag.name for tag in tag_map.get(row.resource_id, [])],
        )
        for row in page
    ]
    return PageOut(items=items, next_cursor=next_cursor)
