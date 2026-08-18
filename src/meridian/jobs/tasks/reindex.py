"""system.reindex：从 raw_data 重建投影，按集合 + 资源 id 断点续跑。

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


def _resume_collection_id(ctx: JobContext) -> int | None:
    if ctx.resume_from is None:
        return None
    raw = ctx.resume_from.get("collection_id")
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    return None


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


def _payload_user_id(payload: dict[str, object]) -> int | None:
    raw = payload.get("user_id")
    if raw is None:
        return None
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise InvalidJobError("user_id 必须是整数", user_id=raw)
    return raw


def _skip_resource(
    collection_id: int,
    resource_id: int,
    *,
    resume_collection_id: int | None,
    after_id: int,
    scoped: bool,
) -> bool:
    if scoped and resume_collection_id is not None:
        if collection_id < resume_collection_id:
            return True
        if collection_id > resume_collection_id:
            return False
        return resource_id <= after_id
    return resource_id <= after_id


async def _resolve_collection_ids(ctx: JobContext) -> list[int] | None:
    """解析要重建的集合 id 列表；``None`` 表示全部活资源。

    ``collection_id`` 与 ``slug`` 同时出现时 ``collection_id`` 优先。
    """
    collection_id = _payload_collection_id(ctx.payload)
    slug = _payload_slug(ctx.payload)
    user_id = _payload_user_id(ctx.payload)
    if collection_id is not None:
        async with session_scope(ctx.factory) as session:
            await CollectionService().get(session, collection_id)
        return [collection_id]
    if slug is None:
        if user_id is not None:
            raise InvalidJobError("不能只指定 user_id", user_id=user_id)
        return None
    async with session_scope(ctx.factory) as session:
        stmt = (
            select(DavCollection.id)
            .where(DavCollection.slug == slug, DavCollection.deleted_at.is_(None))
            .order_by(DavCollection.id)
        )
        if user_id is not None:
            stmt = stmt.where(DavCollection.user_id == user_id)
        found = [int(item) for item in (await session.scalars(stmt)).all()]
    if not found:
        if user_id is not None:
            raise NotFoundError("集合不存在", slug=slug, user_id=user_id)
        raise NotFoundError("集合不存在", slug=slug)
    return found


async def _load_live_targets(
    ctx: JobContext, collection_ids: list[int] | None
) -> list[tuple[int, int]]:
    """``(collection_id, resource_id)``，按集合 id、资源 id 排序。"""
    repo = ResourceRepository()
    async with session_scope(ctx.factory) as session:
        if collection_ids is None:
            live = await repo.list_live(session)
            return [(int(item.collection_id), int(item.id)) for item in live]
        rows: list[tuple[int, int]] = []
        for cid in collection_ids:
            live = await repo.list_live(session, cid)
            rows.extend((int(item.collection_id), int(item.id)) for item in live)
        return rows


async def run(ctx: JobContext) -> None:
    collection_ids = await _resolve_collection_ids(ctx)
    after_id = _resume_after_id(ctx)
    resume_collection_id = _resume_collection_id(ctx)
    scoped = collection_ids is not None
    targets = await _load_live_targets(ctx, collection_ids)
    pending = [
        (collection_id, resource_id)
        for collection_id, resource_id in targets
        if not _skip_resource(
            collection_id,
            resource_id,
            resume_collection_id=resume_collection_id,
            after_id=after_id,
            scoped=scoped,
        )
    ]
    total = len(targets)
    done = total - len(pending)
    await ctx.report(done, total)
    for collection_id, resource_id in pending:
        async with session_scope(ctx.factory) as session:
            resource = await session.get(DavResource, resource_id)
            if resource is not None and resource.deleted_at is None:
                await ResourceService(ctx.runtime).reindex_one(session, resource)
        done += 1
        await ctx.checkpoint(
            {"collection_id": collection_id, "after_id": resource_id, "done": done}
        )
        if await ctx.should_cancel():
            log.info(
                "meridian.jobs.reindex.cancelled",
                done=done,
                total=total,
                collection_ids=collection_ids,
            )
            return
        await ctx.report(done, total)
    log.info(
        "meridian.jobs.reindex.done",
        done=done,
        total=total,
        collection_ids=collection_ids,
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
