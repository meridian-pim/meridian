"""滚动 calendar_occurrences 预展开窗口。

对每个带 ``calendar_index.is_recurring`` 的存活日历资源调用
``EventService.rebuild_projection``。单条 ICS 解析失败只记日志，不中断整批。
事务边界：调用方持有 session；本任务只 flush，不 commit。
"""

from __future__ import annotations

import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.config import Settings
from meridian.core.logging import get_logger
from meridian.db.models.calendar_index import CalendarIndex
from meridian.db.models.collection import DavCollection
from meridian.db.models.resource import DavResource
from meridian.db.models.user import User
from meridian.domain.events.service import EventService
from meridian.formats.ical.parse import parse as parse_ical

log = get_logger(__name__)


async def run_occurrence_window(session: AsyncSession, settings: Settings) -> int:
    """重建当前窗口内的重复事件投影。返回成功重建的资源数。"""
    stmt = (
        select(DavResource, DavCollection, User)
        .join(CalendarIndex, CalendarIndex.resource_id == DavResource.id)
        .join(DavCollection, DavCollection.id == DavResource.collection_id)
        .join(User, User.id == DavCollection.user_id)
        .where(
            DavResource.deleted_at.is_(None),
            DavCollection.deleted_at.is_(None),
            CalendarIndex.is_recurring.is_(True),
        )
        .order_by(DavResource.id)
    )
    rows = (await session.execute(stmt)).all()
    events = EventService(settings)
    rebuilt = 0
    failed = 0
    for resource, collection, user in rows:
        default_tzid = user.default_tzid or settings.default_tzid
        try:
            parsed = await asyncio.to_thread(
                parse_ical, resource.raw_data, default_tzid=default_tzid
            )
            await events.rebuild_projection(session, resource, parsed, default_tzid=default_tzid)
        except Exception:
            failed += 1
            log.exception(
                "meridian.jobs.occurrence_window.resource_failed",
                resource_id=resource.id,
                collection_id=collection.id,
            )
            continue
        rebuilt += 1
    log.info(
        "meridian.jobs.occurrence_window.done",
        rebuilt=rebuilt,
        failed=failed,
        candidates=len(rows),
    )
    return rebuilt
