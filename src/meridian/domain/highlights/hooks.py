"""联系人写入后入队 Highlights 对账。

与 ResourceService 同事务 flush；commit 后由 worker 执行。
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from meridian.db.types import JobTrigger
from meridian.domain.app_settings.runtime import RuntimeSettings


async def enqueue_contact_reconcile(
    session: AsyncSession, *, resource_id: int, runtime: RuntimeSettings
) -> None:
    """入队单联系人对账。同一 contact 已有 pending/running 则复用该行。"""
    import meridian.jobs.tasks  # noqa: F401
    from meridian.domain.jobs.service import JobService

    await JobService().enqueue(
        session,
        "highlights",
        payload={"contact_resource_id": resource_id, "_trigger": JobTrigger.HOOK},
        trigger=JobTrigger.HOOK,
        dedupe_key=f"hook:highlights:contact:{resource_id}",
        max_attempts=runtime.jobs.highlights_max_attempts,
        enqueued_by="hook",
    )
