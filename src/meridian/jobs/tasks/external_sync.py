"""按源执行外部 CalDAV 同步。远端错误记日志，不抛给 worker。"""

from __future__ import annotations

from meridian.core.clock import get_clock
from meridian.core.config import get_settings
from meridian.core.errors import InvalidJobError
from meridian.core.job_registry import JobDescriptor, register
from meridian.core.logging import get_logger
from meridian.db.session import session_scope
from meridian.db.types import JobTrigger
from meridian.domain.jobs.service import JobService
from meridian.jobs.context import JobContext
from meridian.jobs.handlers import register_handler
from meridian.sync.engine import SyncEngine

log = get_logger(__name__)


def _parse_source_id(payload: dict[str, object]) -> int:
    raw = payload.get("source_id")
    if isinstance(raw, bool) or raw is None:
        raise InvalidJobError("source_id 必须是整数", source_id=raw)
    if isinstance(raw, int):
        return raw
    if isinstance(raw, str) and raw.isdigit():
        return int(raw)
    raise InvalidJobError("source_id 必须是整数", source_id=raw)


def _parse_force(payload: dict[str, object]) -> bool:
    raw = payload.get("force", False)
    if not isinstance(raw, bool):
        raise InvalidJobError("force 必须是布尔值", force=raw)
    return raw


async def run(ctx: JobContext) -> None:
    source_id = _parse_source_id(ctx.payload)
    force = _parse_force(ctx.payload)
    await ctx.report(0, 1, "starting")
    result = await SyncEngine(
        ctx.factory,
        runtime=ctx.runtime,
        app_secret=get_settings().app_secret,
    ).sync_source(source_id, force=force)
    if result.error:
        log.warning(
            "meridian.sync.remote_error",
            source_id=source_id,
            error=result.error,
        )
    if result.more_pending:
        async with session_scope(ctx.factory) as session:
            await JobService().enqueue(
                session,
                "external_sync",
                payload={"source_id": source_id},
                trigger=JobTrigger.RETRY,
                dedupe_key=f"external_sync:{source_id}",
                run_after=get_clock().now(),
                enqueued_by="sync",
            )
    await ctx.report(1, 1, "done")


register(
    JobDescriptor(
        name="external_sync",
        title="外部日历源同步",
        description="拉取一个外部 CalDAV 或 ICS 源并写入本地日历",
        timeout_seconds=3600,
        max_attempts=3,
        max_concurrent_runs=4,
        concurrency_key="external_sync",
        concurrency_key_payload_fields=("source_id",),
    )
)
register_handler("external_sync", run)
