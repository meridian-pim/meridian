"""回收站列表与恢复。"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from re import IGNORECASE, MULTILINE
from re import compile as re_compile
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Query, Request
from sqlalchemy import select

from meridian.api.deps import ApiSession, ApiUser, rest_write_meta
from meridian.api.pagination import clamp_limit
from meridian.api.schemas.common import PageOut
from meridian.api.schemas.misc import ResourceAckOut, TrashEntryKind, TrashEntryOut
from meridian.api.v1.typed_resources import load_typed_resource
from meridian.db.models.calendar_index import CalendarIndex
from meridian.db.models.contact_index import ContactIndex
from meridian.db.models.resource import DavResource
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.trash.service import TrashService

router = APIRouter(prefix="/trash", tags=["trash"])

_COMPONENT_TO_TYPE: dict[str, TrashEntryKind] = {
    "VEVENT": "event",
    "VTODO": "task",
    "VCARD": "contact",
    "VJOURNAL": "journal",
}
_SUMMARY_LINE = re_compile(
    r"^(?:[A-Za-z0-9-]+\.)?SUMMARY(?:;[^:]*)?:(.*)$",
    IGNORECASE | MULTILINE,
)
_FN_LINE = re_compile(
    r"^(?:[A-Za-z0-9-]+\.)?FN(?:;[^:]*)?:(.*)$",
    IGNORECASE | MULTILINE,
)


def _item(row: Any, title: str | None) -> TrashEntryOut:
    return TrashEntryOut.model_validate(
        {
            "id": row.id,
            "type": _COMPONENT_TO_TYPE.get(row.component_type, "other"),
            "title": title,
            "uid": row.uid,
            "href": row.href,
            "collection_id": row.collection_id,
            "deleted_at": row.deleted_at.isoformat() if row.deleted_at is not None else None,
            "etag": row.etag,
        }
    )


def _title_from_raw(component_type: str, raw_data: str) -> str | None:
    """投影被软删清空后的兜底：从已加载的 raw_data 取 SUMMARY / FN，不是完整解析。"""
    pattern = _FN_LINE if component_type == "VCARD" else _SUMMARY_LINE
    match = pattern.search(raw_data.replace("\r\n", "\n").replace("\r", "\n"))
    if match is None:
        return None
    value = match.group(1).strip()
    return value or None


async def _titles_for(session: Any, rows: list[Any]) -> dict[int, str | None]:
    """一次 JOIN 投影表取标题；缺行时用 raw_data 兜底。"""
    ids = [row.id for row in rows]
    titles: dict[int, str | None] = {}
    if ids:
        stmt = (
            select(DavResource.id, ContactIndex.display_name, CalendarIndex.summary)
            .outerjoin(ContactIndex, ContactIndex.resource_id == DavResource.id)
            .outerjoin(CalendarIndex, CalendarIndex.resource_id == DavResource.id)
            .where(DavResource.id.in_(ids))
        )
        for resource_id, display_name, summary in (await session.execute(stmt)).all():
            if display_name:
                titles[int(resource_id)] = str(display_name)
            elif summary:
                titles[int(resource_id)] = str(summary)
    for row in rows:
        current = titles.get(row.id)
        if current:
            continue
        titles[row.id] = _title_from_raw(row.component_type, row.raw_data)
    return titles


@router.get("", summary="回收站", response_model=PageOut[TrashEntryOut])
async def list_trash(
    request: Request,
    session: ApiSession,
    user: ApiUser,
    type: str | None = Query(default=None),
    types: list[str] | None = Query(default=None),
    q: str | None = Query(default=None),
    deleted_after: date | None = Query(default=None, description="删除日期起点（含）"),
    deleted_before: date | None = Query(default=None, description="删除日期终点（含）"),
    order: str = Query(default="desc", pattern="^(asc|desc)$"),
    limit: int | None = Query(default=None),
    cursor: str | None = Query(default=None),
) -> PageOut[TrashEntryOut]:
    runtime: RuntimeSettings = request.state.runtime
    page = await TrashService(runtime).list(
        session,
        user.id,
        type=type,
        types=types,
        q=q,
        deleted_after=(
            None
            if deleted_after is None
            else datetime.combine(deleted_after, time.min, tzinfo=ZoneInfo(user.default_tzid))
        ),
        deleted_before=(
            None
            if deleted_before is None
            else datetime.combine(
                deleted_before + timedelta(days=1),
                time.min,
                tzinfo=ZoneInfo(user.default_tzid),
            )
        ),
        order=order,
        limit=clamp_limit(limit),
        cursor=cursor,
    )
    titles = await _titles_for(session, page.items)
    return PageOut(
        items=[_item(row, titles.get(row.id)) for row in page.items],
        next_cursor=page.next_cursor,
    )


@router.post(
    "/{kind}/{resource_id}/restore",
    summary="从回收站恢复",
    response_model=ResourceAckOut,
)
async def restore_trashed(
    kind: str,
    resource_id: str,
    request: Request,
    session: ApiSession,
    user: ApiUser,
) -> ResourceAckOut:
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
    return ResourceAckOut(
        id=result.resource_id,
        href=result.href,
        etag=result.etag,
        uid=result.uid,
    )
