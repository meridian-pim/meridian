"""自动化脚本 job handler；Python 与服务进程具有相同操作系统权限。"""

from __future__ import annotations

import asyncio
import inspect
from datetime import date, datetime
from typing import Any

from pydantic import TypeAdapter
from sqlalchemy import select

from meridian.core.clock import get_clock
from meridian.core.errors import InvalidJobError
from meridian.core.job_registry import JobDescriptor, register
from meridian.core.logging import get_logger
from meridian.db.models.automation import AutomationRule
from meridian.db.session import session_scope
from meridian.db.types import ActorType, ChangeSource
from meridian.domain.automations.service import next_scheduled_time
from meridian.domain.events.write import EventWriteService
from meridian.domain.resources.schemas import WriteMeta
from meridian.domain.tasks.write import TaskWriteService
from meridian.formats.ical.from_fields import EventFields, TaskFields
from meridian.jobs.context import JobContext
from meridian.jobs.handlers import register_handler

JOB_NAME = "automation.execute"
log = get_logger(__name__)


class AutomationHost:
    """脚本上下文；只开放事件数据、日志和受控 Event/Task 创建操作。"""

    def __init__(self, event: dict[str, object], ctx: JobContext, user_id: int) -> None:
        self.event = event
        self._ctx = ctx
        self._user_id = user_id

    def log(self, message: str) -> None:
        """输出不含脚本全文或凭据的限长消息。"""
        log.info("meridian.automation.script", message=message[:1000])

    async def create_task(self, calendar_id: int, fields: dict[str, object]) -> int:
        """在用户日历创建 VTODO；日期参数使用 ISO 8601 字符串。"""
        task = TypeAdapter(TaskFields).validate_python(_temporal_values(fields))
        async with session_scope(self._ctx.factory) as session:
            result = await TaskWriteService(self._ctx.runtime).create(
                session,
                self._user_id,
                calendar_id,
                task,
                WriteMeta(
                    actor_type=ActorType.AGENT, actor_id=self._user_id, source=ChangeSource.JOB
                ),
            )
        return result.resource_id

    async def create_event(self, calendar_id: int, fields: dict[str, object]) -> int:
        """在用户日历创建 VEVENT；日期参数使用 ISO 8601 字符串。"""
        event_fields = TypeAdapter(EventFields).validate_python(_temporal_values(fields))
        async with session_scope(self._ctx.factory) as session:
            result = await EventWriteService(self._ctx.runtime).create(
                session,
                self._user_id,
                calendar_id,
                event_fields,
                WriteMeta(
                    actor_type=ActorType.AGENT, actor_id=self._user_id, source=ChangeSource.JOB
                ),
            )
        return result.resource_id


def _temporal_values(fields: dict[str, object]) -> dict[str, object]:
    """解析脚本 DTO 中明确指定的 ISO 日期字段。"""
    values = dict(fields)
    for key in ("dtstart", "dtend", "due"):
        value = values.get(key)
        if isinstance(value, str):
            try:
                values[key] = (
                    datetime.fromisoformat(value) if "T" in value else date.fromisoformat(value)
                )
            except ValueError as exc:
                raise InvalidJobError(f"{key} 必须是 ISO 8601 日期或时间") from exc
    return values


async def run(ctx: JobContext) -> None:
    """读取规则当前版本并执行其 Python run(event, api) 函数。"""
    raw_id = ctx.payload.get("rule_id")
    event = ctx.payload.get("event", {})
    if not isinstance(raw_id, int) or isinstance(raw_id, bool) or not isinstance(event, dict):
        raise InvalidJobError("自动化 job payload 无效")
    async with session_scope(ctx.factory) as session:
        rule = await session.get(AutomationRule, raw_id)
        if rule is None or not rule.enabled:
            return
        script = rule.script
        rule_version = rule.version
        user_id = rule.user_id
    event = {**event, "user_id": user_id}
    scope: dict[str, Any] = {
        "__builtins__": {
            "abs": abs,
            "all": all,
            "any": any,
            "bool": bool,
            "dict": dict,
            "enumerate": enumerate,
            "float": float,
            "int": int,
            "len": len,
            "list": list,
            "max": max,
            "min": min,
            "range": range,
            "set": set,
            "str": str,
            "sum": sum,
            "tuple": tuple,
        }
    }
    # nosemgrep: bandit.B102
    exec(compile(script, f"automation:{raw_id}:v{rule_version}", "exec"), scope)  # noqa: S102
    callback = scope.get("run")
    if not callable(callback) or not inspect.iscoroutinefunction(callback):
        raise InvalidJobError("Python 脚本必须定义 async def run(event, api)")
    result = callback(event, AutomationHost(event, ctx, user_id))
    if inspect.isawaitable(result):
        await asyncio.wait_for(result, timeout=30)


async def dispatch(ctx: JobContext) -> None:
    """固定每分钟扫描到期规则，并与队列写入原子提交。"""
    from meridian.domain.jobs.service import JobService

    now = get_clock().now()
    async with session_scope(ctx.factory) as session:
        rules = list(
            (
                await session.scalars(
                    select(AutomationRule)
                    .where(
                        AutomationRule.enabled.is_(True),
                        AutomationRule.trigger_type.in_(("interval", "cron")),
                        AutomationRule.next_run_at <= now,
                    )
                    .order_by(AutomationRule.id)
                    .with_for_update(skip_locked=True)
                )
            ).all()
        )
        for rule in rules:
            due = rule.next_run_at
            if due is None:
                continue
            await JobService().enqueue(
                session,
                JOB_NAME,
                payload={
                    "rule_id": rule.id,
                    "version": rule.version,
                    "event": {
                        "source": "schedule",
                        "scheduled_at": due.isoformat(),
                        "user_id": rule.user_id,
                    },
                },
                trigger="cron",
                dedupe_key=f"automation:{rule.id}:scheduled:{due.isoformat()}",
            )
            rule.last_triggered_at = now
            rule.next_run_at = next_scheduled_time(rule, now)


register(
    JobDescriptor(
        name=JOB_NAME,
        title="自动化脚本",
        description="执行单用户 Python 自动化脚本",
        timeout_seconds=30,
        max_attempts=3,
    )
)
register_handler(JOB_NAME, run)
register(
    JobDescriptor(
        name="automation.dispatch",
        title="自动化调度",
        description="检查自动化 cron 和 interval 规则",
        default_interval_seconds=60,
        timeout_seconds=30,
        max_attempts=3,
        hidden=True,
    )
)
register_handler("automation.dispatch", dispatch)
