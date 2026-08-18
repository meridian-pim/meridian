"""滚动 calendar_occurrences 预展开窗口。

对每个带 ``calendar_index.is_recurring`` 的存活日历资源调用
``EventService.rebuild_projection``。单条 ICS 解析失败只记日志，不中断整批。
``run_occurrence_window``：调用方持有 session；只 flush，不 commit。
``run`` 走任务平台：先短事务列出候选 id，再按资源单独提交；每条之后写
checkpoint、探测取消、上报进度。ICS 失败仍推进 ``after_id``，避免毒行死循环。
"""

from __future__ import annotations

import asyncio
from typing import Any

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.job_registry import JobDescriptor, register
from meridian.core.logging import get_logger
from meridian.db.models.calendar_index import CalendarIndex
from meridian.db.models.collection import DavCollection
from meridian.db.models.resource import DavResource
from meridian.db.models.user import User
from meridian.db.session import session_scope
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.events.service import EventService
from meridian.formats.ical.parse import parse as parse_ical
from meridian.jobs.context import JobContext
from meridian.jobs.handlers import register_handler

log = get_logger(__name__)


def _live_recurring_stmt(stmt: Select[Any]) -> Select[Any]:
    """与 ``run_occurrence_window`` 相同的 join / 过滤 / 排序。"""
    return (
        stmt.join(CalendarIndex, CalendarIndex.resource_id == DavResource.id)
        .join(DavCollection, DavCollection.id == DavResource.collection_id)
        .join(User, User.id == DavCollection.user_id)
        .where(
            DavResource.deleted_at.is_(None),
            DavCollection.deleted_at.is_(None),
            CalendarIndex.is_recurring.is_(True),
        )
        .order_by(DavResource.id)
    )


def _resume_after_id(ctx: JobContext) -> int:
    if ctx.resume_from is None:
        return 0
    raw = ctx.resume_from.get("after_id", 0)
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    return 0


async def _rebuild_one(
    session: AsyncSession,
    resource: DavResource,
    collection: DavCollection,
    user: User,
    runtime: RuntimeSettings,
) -> bool:
    """解析并重建单条投影。成功返回 True；ICS 失败记日志返回 False。"""
    default_tzid = user.default_tzid or runtime.users.default_tzid
    try:
        parsed = await asyncio.to_thread(parse_ical, resource.raw_data, default_tzid=default_tzid)
        await EventService(runtime).rebuild_projection(
            session, resource, parsed, default_tzid=default_tzid
        )
    except Exception:
        log.exception(
            "meridian.jobs.occurrence_window.resource_failed",
            resource_id=resource.id,
            collection_id=collection.id,
        )
        return False
    return True


async def run_occurrence_window(session: AsyncSession, runtime: RuntimeSettings) -> int:
    """重建当前窗口内的重复事件投影。返回成功重建的资源数。"""
    stmt = _live_recurring_stmt(select(DavResource, DavCollection, User))
    rows = (await session.execute(stmt)).all()
    rebuilt = 0
    failed = 0
    for resource, collection, user in rows:
        if await _rebuild_one(session, resource, collection, user, runtime):
            rebuilt += 1
        else:
            failed += 1
    log.info(
        "meridian.jobs.occurrence_window.done",
        rebuilt=rebuilt,
        failed=failed,
        candidates=len(rows),
    )
    return rebuilt


async def run(ctx: JobContext) -> None:
    after_id = _resume_after_id(ctx)
    async with session_scope(ctx.factory) as session:
        ids = list((await session.scalars(_live_recurring_stmt(select(DavResource.id)))).all())
    pending = [resource_id for resource_id in ids if resource_id > after_id]
    total = len(ids)
    done = total - len(pending)
    for resource_id in pending:
        async with session_scope(ctx.factory) as session:
            row = (
                await session.execute(
                    select(DavResource, DavCollection, User)
                    .join(DavCollection, DavCollection.id == DavResource.collection_id)
                    .join(User, User.id == DavCollection.user_id)
                    .where(DavResource.id == resource_id)
                )
            ).one_or_none()
            if row is not None:
                resource, collection, user = row
                if resource.deleted_at is None and collection.deleted_at is None:
                    await _rebuild_one(session, resource, collection, user, ctx.runtime)
        done += 1
        await ctx.checkpoint({"after_id": resource_id, "done": done})
        if await ctx.should_cancel():
            log.info(
                "meridian.jobs.occurrence_window.cancelled",
                done=done,
                total=total,
            )
            return
        await ctx.report(done, total, "rebuilding")
    log.info("meridian.jobs.occurrence_window.done", done=done, total=total)


register(
    JobDescriptor(
        name="occurrence_window",
        title="滚动 occurrence 窗口",
        description="重建重复事件在当前窗口内的投影",
        default_cron="17 3 * * *",
        concurrency_key="occurrence_window",
        resumable=True,
    )
)
register_handler("occurrence_window", run)
