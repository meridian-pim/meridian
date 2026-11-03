"""标签重命名 / 合并 / 删除：按块重写 CATEGORIES，最后改 ``tags`` 行。

cron 不入队。``run`` 自开 ``session_scope``，每块提交一次。
每次 chunk 重新查询仍挂着旧标签的存活资源，不拍快照，所以可重跑。
"""

from __future__ import annotations

from meridian.core.errors import InvalidJobError
from meridian.core.job_registry import JobDescriptor, register
from meridian.core.logging import get_logger
from meridian.db.session import session_scope
from meridian.db.types import ActorType, ChangeSource
from meridian.domain.resources.schemas import WriteMeta
from meridian.domain.tags.service import TagService
from meridian.jobs.context import JobContext
from meridian.jobs.handlers import register_handler

log = get_logger(__name__)

JOB_NAME = "tags.rewrite"
CHUNK_SIZE = 50


def _payload_int(payload: dict[str, object], key: str) -> int:
    raw = payload.get(key)
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise InvalidJobError(f"{key} 必须是整数", **{key: raw})
    return raw


def _payload_str(payload: dict[str, object], key: str) -> str:
    raw = payload.get(key)
    if not isinstance(raw, str) or not raw.strip():
        raise InvalidJobError(f"{key} 必须是非空字符串", **{key: raw})
    return raw


def _payload_optional_str(payload: dict[str, object], key: str) -> str | None:
    raw = payload.get(key)
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise InvalidJobError(f"{key} 必须是字符串或 null", **{key: raw})
    return raw


def _payload_bool(payload: dict[str, object], key: str) -> bool:
    raw = payload.get(key)
    if not isinstance(raw, bool):
        raise InvalidJobError(f"{key} 必须是布尔值", **{key: raw})
    return raw


def _write_meta(user_id: int) -> WriteMeta:
    return WriteMeta(actor_type=ActorType.USER, actor_id=user_id, source=ChangeSource.JOB)


async def run(ctx: JobContext) -> None:
    user_id = _payload_int(ctx.payload, "user_id")
    name = _payload_str(ctx.payload, "name")
    new_name = _payload_optional_str(ctx.payload, "new_name")
    apply_color = _payload_bool(ctx.payload, "apply_color")
    color = _payload_optional_str(ctx.payload, "color") if apply_color else None
    target_existed = _payload_bool(ctx.payload, "target_existed")
    meta = _write_meta(user_id)
    tags = TagService()

    async with session_scope(ctx.factory) as session:
        remaining = await tags.count_live(session, user_id, name)
    processed = 0
    total = remaining
    await ctx.report(processed, total, "starting")

    # ponytail: a CalDAV client can PUT the old CATEGORIES onto an already-rewritten
    # resource after finalize; re-running the job finishes stragglers. Upgrade path
    # is locking the tag (or its resources) for the rewrite — deliberately not doing that.
    while True:
        if await ctx.should_cancel():
            log.info(
                "meridian.jobs.tags.rewrite.cancelled",
                user_id=user_id,
                name=name,
                processed=processed,
            )
            return
        async with session_scope(ctx.factory) as session:
            n = await tags.rewrite_chunk(
                session,
                user_id,
                name,
                new_display=new_name,
                runtime=ctx.runtime,
                meta=meta,
                limit=CHUNK_SIZE,
            )
            remaining = await tags.count_live(session, user_id, name)
            if n == 0:
                await tags.finalize(
                    session,
                    user_id,
                    name,
                    new_name=new_name,
                    color=color,
                    apply_color=apply_color,
                    target_existed=target_existed,
                )
                remaining = 0
        processed += n
        total = max(total, processed + remaining)
        await ctx.report(processed, total, "done" if n == 0 else "rewriting")
        if n == 0:
            break
    log.info(
        "meridian.jobs.tags.rewrite.done",
        user_id=user_id,
        name=name,
        processed=processed,
    )


register(
    JobDescriptor(
        name=JOB_NAME,
        title="标签改写",
        description="重命名、合并或删除标签：按块重写存活资源的 CATEGORIES，最后改 tags 行",
        timeout_seconds=3600,
        max_attempts=3,
        max_concurrent_runs=4,
        concurrency_key=JOB_NAME,
        concurrency_key_payload_fields=("user_id",),
        resumable=False,
    )
)
register_handler(JOB_NAME, run)
