"""system.reindex：从 raw_data 重建投影，按资源 id 断点续跑。

同步路径仍是 ``meridian reindex`` CLI。本任务是平台异步路径：每条资源单独
提交后再写 checkpoint，中断后续跑不会丢掉已重建的投影，也不会跳过未提交的。
"""

from __future__ import annotations

from sqlalchemy import select

from meridian.core.errors import InvalidJobError, NotFoundError
from meridian.core.job_registry import JobDescriptor, register
from meridian.core.logging import get_logger
from meridian.db.models.collection import DavCollection
from meridian.db.models.resource import DavResource
from meridian.db.session import session_scope
from meridian.domain.collections.service import CollectionService
from meridian.domain.resources.repository import ResourceRepository
from meridian.domain.resources.service import ResourceService
from meridian.jobs.context import JobContext
from meridian.jobs.handlers import register_handler

log = get_logger(__name__)


def _resume_after_id(ctx: JobContext) -> int:
    if ctx.resume_from is None:
        return 0
    raw = ctx.resume_from.get("after_id", 0)
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    return 0


def _payload_collection_id(payload: dict[str, object]) -> int | None:
    raw = payload.get("collection_id")
    if raw is None:
        return None
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise InvalidJobError("collection_id 必须是整数", collection_id=raw)
    return raw


def _payload_slug(payload: dict[str, object]) -> str | None:
    raw = payload.get("slug")
    if raw is None:
        return None
    if not isinstance(raw, str) or not raw.strip():
        raise InvalidJobError("slug 必须是非空字符串", slug=raw)
    return raw.strip()


async def _resolve_collection_id(ctx: JobContext) -> int | None:
    collection_id = _payload_collection_id(ctx.payload)
    slug = _payload_slug(ctx.payload)
    if collection_id is not None:
        async with session_scope(ctx.factory) as session:
            await CollectionService().get(session, collection_id)
        return collection_id
    if slug is None:
        return None
    async with session_scope(ctx.factory) as session:
        stmt = (
            select(DavCollection.id)
            .where(DavCollection.slug == slug, DavCollection.deleted_at.is_(None))
            .order_by(DavCollection.id)
            .limit(1)
        )
        found = await session.scalar(stmt)
        if found is None:
            raise NotFoundError("集合不存在", slug=slug)
        return int(found)


async def run(ctx: JobContext) -> None:
    collection_id = await _resolve_collection_id(ctx)
    after_id = _resume_after_id(ctx)
    async with session_scope(ctx.factory) as session:
        live = await ResourceRepository().list_live(session, collection_id)
        ids = [item.id for item in live]
    pending = [resource_id for resource_id in ids if resource_id > after_id]
    total = len(ids)
    done = total - len(pending)
    await ctx.report(done, total)
    for resource_id in pending:
        async with session_scope(ctx.factory) as session:
            resource = await session.get(DavResource, resource_id)
            if resource is not None and resource.deleted_at is None:
                await ResourceService(ctx.runtime).reindex_one(session, resource)
        done += 1
        await ctx.checkpoint({"after_id": resource_id, "done": done})
        if await ctx.should_cancel():
            log.info(
                "meridian.jobs.reindex.cancelled",
                done=done,
                total=total,
                collection_id=collection_id,
            )
            return
        await ctx.report(done, total)
    log.info(
        "meridian.jobs.reindex.done",
        done=done,
        total=total,
        collection_id=collection_id,
    )


register(
    JobDescriptor(
        name="system.reindex",
        title="重建投影",
        description="从 raw_data 重建日历/联系人投影，可按集合或断点续跑",
        default_cron=None,
        timeout_seconds=3600,
        max_attempts=3,
        backoff_seconds=(30, 120, 600),
        resumable=True,
        concurrency_key="system.reindex",
    )
)
register_handler("system.reindex", run)
