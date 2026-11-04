"""每日 Highlights 对账：窗口滚动、单联系人增量、存量用户补建。

cron tick 只入队。``run`` 自开 ``session_scope`` 并提交。
payload 带 ``contact_resource_id`` 时只重算该联系人，否则按用户隔离全量对账。
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.errors import InvalidJobError
from meridian.core.job_registry import JobDescriptor, register
from meridian.core.logging import get_logger
from meridian.db.models.user import User
from meridian.db.session import session_scope
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.jobs.context import JobContext
from meridian.jobs.handlers import register_handler

log = get_logger(__name__)


def _contact_resource_id(payload: dict[str, object]) -> int | None:
    raw = payload.get("contact_resource_id")
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw
    if isinstance(raw, str) and raw.isdigit():
        return int(raw)
    return None


def _user_id(payload: dict[str, object]) -> int | None:
    """解析配置变更任务的目标用户；显式但非法的值作为任务错误暴露。"""
    if "user_id" not in payload:
        return None
    raw = payload["user_id"]
    if isinstance(raw, bool):
        raise InvalidJobError("Highlights user_id 不能是布尔值")
    if isinstance(raw, int) and raw > 0:
        return raw
    if isinstance(raw, str) and raw.isdigit() and int(raw) > 0:
        return int(raw)
    raise InvalidJobError("Highlights user_id 必须是正整数")


async def run_highlights(session: AsyncSession, runtime: RuntimeSettings) -> None:
    """全量对账（CLI / 测试直接调用）。调用方持有 session；只 flush。"""
    from meridian.domain.highlights.service import HighlightsService

    await HighlightsService(runtime).reconcile_all(session)


async def run(ctx: JobContext) -> None:
    from meridian.domain.highlights.service import HighlightsService

    contact_id = _contact_resource_id(ctx.payload)
    if contact_id is not None:
        async with session_scope(ctx.factory) as session:
            await HighlightsService(ctx.runtime).reconcile_contact(session, contact_id)
        return

    user_id = _user_id(ctx.payload)
    if user_id is not None:
        async with session_scope(ctx.factory) as session:
            await HighlightsService(ctx.runtime).reconcile_user(session, user_id)
        return

    async with session_scope(ctx.factory) as session:
        user_ids = list(
            (
                await session.scalars(
                    select(User.id).where(User.deleted_at.is_(None)).order_by(User.id)
                )
            ).all()
        )
    for user_id in user_ids:
        try:
            async with session_scope(ctx.factory) as session:
                await HighlightsService(ctx.runtime).reconcile_user(session, user_id)
        except Exception:
            log.exception("meridian.jobs.highlights.user_failed", user_id=user_id)


register(
    JobDescriptor(
        name="highlights",
        title="Highlights 对账",
        description="按窗口重算联系人派生的 Highlights 日历事件",
        default_cron="17 2 * * *",
        concurrency_key="highlights",
        resumable=False,
    )
)
register_handler("highlights", run)
