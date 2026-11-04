"""联系人写入后入队 Highlights 对账。

与 ResourceService 同事务 flush；commit 后由 worker 执行。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping

from sqlalchemy.ext.asyncio import AsyncSession

from meridian.db.types import JobTrigger
from meridian.domain.app_settings.runtime import RuntimeSettings


async def enqueue_contact_reconcile(
    session: AsyncSession, *, resource_id: int, runtime: RuntimeSettings
) -> None:
    """入队单联系人对账。同一 contact 已有活动项则复用该行。"""
    import meridian.jobs.tasks  # noqa: F401
    from meridian.domain.jobs.service import JobService

    await JobService().enqueue(
        session,
        "highlights",
        payload={"contact_resource_id": resource_id},
        trigger=JobTrigger.HOOK,
        dedupe_key=f"hook:highlights:contact:{resource_id}",
        max_attempts=runtime.jobs.highlights_max_attempts,
        enqueued_by="hook",
    )


async def enqueue_user_reconcile(
    session: AsyncSession,
    *,
    user_id: int,
    settings: Mapping[str, object],
    runtime: RuntimeSettings,
) -> None:
    """配置变化后入队该用户的完整 Highlights 对账。"""
    import meridian.jobs.tasks  # noqa: F401
    from meridian.domain.jobs.service import JobService

    encoded = json.dumps(dict(settings), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:16]
    await JobService().enqueue(
        session,
        "highlights",
        payload={"user_id": user_id},
        trigger=JobTrigger.ON_CHANGE,
        dedupe_key=f"on_change:highlights:user:{user_id}:{digest}",
        max_attempts=runtime.jobs.highlights_max_attempts,
        enqueued_by="user-settings",
    )
