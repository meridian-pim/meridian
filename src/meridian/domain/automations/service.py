"""自动化规则存储、触发匹配与队列投递。"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any, cast
from zoneinfo import ZoneInfo

from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.errors import InvalidPayloadError, NotFoundError
from meridian.db.models.automation import AutomationRule
from meridian.db.models.jobs import JobQueueItem, JobRun
from meridian.domain.automations.schemas import AutomationRuleIn
from meridian.domain.jobs.service import JobService

JOB_NAME = "automation.execute"


def matches(rule: AutomationRule, resource: dict[str, object]) -> bool:
    """匹配受限的 JSON 字段相等条件；不解释 Python、SQL 或查询表达式。"""
    if not rule.enabled:
        return False
    component = resource.get("component")
    allowed = rule.trigger_config.get("components", ["VEVENT", "VTODO"])
    if rule.trigger_type == "on_change" and isinstance(allowed, list) and component not in allowed:
        return False
    for key, expected in rule.match.items():
        actual = resource.get(key)
        if isinstance(expected, str) and isinstance(actual, str):
            if expected.casefold() not in actual.casefold():
                return False
        elif actual != expected:
            return False
    return True


class AutomationService:
    """通过同一个数据库 session 管理规则并投递现有 PostgreSQL jobs。"""

    async def list_rules(self, session: AsyncSession, user_id: int) -> list[AutomationRule]:
        """按 ID 稳定列出规则。"""
        return list(
            (
                await session.scalars(
                    select(AutomationRule)
                    .where(AutomationRule.user_id == user_id)
                    .order_by(AutomationRule.id)
                )
            ).all()
        )

    async def get(
        self, session: AsyncSession, rule_id: int, user_id: int | None = None
    ) -> AutomationRule:
        """读取规则，不存在时返回领域错误。"""
        rule = await session.get(AutomationRule, rule_id)
        if rule is not None and user_id is not None and rule.user_id != user_id:
            rule = None
        if rule is None:
            raise NotFoundError("自动化规则不存在", rule_id=rule_id)
        return rule

    async def runs(
        self, session: AsyncSession, rule_id: int, user_id: int, limit: int = 100
    ) -> list[dict[str, object]]:
        """读取规则最近的队列和 worker 执行状态。"""
        await self.get(session, rule_id, user_id)
        stmt = (
            select(JobQueueItem, JobRun)
            .outerjoin(JobRun, JobRun.queue_id == JobQueueItem.id)
            .where(
                JobQueueItem.job_name == JOB_NAME,
                JobQueueItem.payload["rule_id"].as_integer() == rule_id,
            )
            .order_by(JobQueueItem.id.desc())
            .limit(max(1, min(limit, 100)))
        )
        rows = (await session.execute(stmt)).all()
        return [
            {
                "run_id": None if run is None else run.id,
                "queue_id": queue.id,
                "state": str(queue.state),
                "status": None if run is None else str(run.status),
                "attempt": queue.attempts,
                "started_at": None if run is None else run.started_at.isoformat(),
                "finished_at": None
                if run is None or run.finished_at is None
                else run.finished_at.isoformat(),
                "error": queue.last_error if run is None else run.error,
            }
            for queue, run in rows
        ]

    async def create(
        self, session: AsyncSession, user_id: int, body: AutomationRuleIn
    ) -> tuple[AutomationRule, str | None]:
        """创建规则；webhook 凭据明文只返回一次，数据库仅保存摘要。"""
        self._validate(body)
        secret = secrets.token_urlsafe(32) if body.trigger_type == "webhook" else None
        rule = AutomationRule(
            user_id=user_id,
            name=body.name,
            enabled=body.enabled,
            trigger_type=body.trigger_type,
            trigger_config=body.trigger_config,
            match=body.match,
            script=body.script,
            secret_hash=None if secret is None else hashlib.sha256(secret.encode()).hexdigest(),
            version=1,
        )
        rule.next_run_at = next_scheduled_time(rule, datetime.now(UTC))
        session.add(rule)
        await session.flush()
        return rule, secret

    async def update(
        self, session: AsyncSession, rule_id: int, user_id: int, body: AutomationRuleIn
    ) -> AutomationRule:
        """原子替换规则内容；webhook 凭据保留不变。"""
        self._validate(body)
        rule = await self.get(session, rule_id, user_id)
        if (body.trigger_type == "webhook") != (rule.secret_hash is not None):
            raise InvalidPayloadError("更新时不能切换 webhook 触发类型，请删除后重建")
        rule.name = body.name
        rule.enabled = body.enabled
        rule.trigger_type = body.trigger_type
        rule.trigger_config = body.trigger_config
        rule.match = body.match
        rule.script = body.script
        rule.version += 1
        rule.updated_at = datetime.now(UTC)
        rule.next_run_at = next_scheduled_time(rule, datetime.now(UTC))
        await session.flush()
        return rule

    async def delete(self, session: AsyncSession, rule_id: int, user_id: int) -> None:
        """删除规则；已排队任务在执行时会发现规则缺失并跳过。"""
        rule = await self.get(session, rule_id, user_id)
        await session.delete(rule)
        await session.flush()

    async def enqueue(
        self, session: AsyncSession, rule: AutomationRule, event: dict[str, object], key: str
    ) -> None:
        """在调用方事务中写入既有队列，提交与触发记录原子化。"""
        await JobService().enqueue(
            session,
            JOB_NAME,
            payload={"rule_id": rule.id, "version": rule.version, "event": event},
            trigger={
                "manual": "manual",
                "webhook": "hook",
                "on_change": "on_change",
                "interval": "cron",
                "cron": "cron",
            }[rule.trigger_type],
            dedupe_key=f"automation:{rule.id}:{key}",
        )

    async def enqueue_resource_write(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        resource_id: int,
        component: str,
        etag: str,
        change_type: str,
        source: str,
    ) -> None:
        """在业务事务中原子入队资源事件；automation job 写入不产生反馈触发。"""
        if source == "job" or component not in {"VEVENT", "VTODO"}:
            return
        event: dict[str, object] = {
            "user_id": user_id,
            "resource_id": resource_id,
            "component": component,
            "etag": etag,
            "change_type": change_type,
        }
        rules = await session.scalars(
            select(AutomationRule).where(
                AutomationRule.enabled.is_(True),
                AutomationRule.trigger_type == "on_change",
                AutomationRule.user_id == user_id,
            )
        )
        for rule in rules:
            if matches(rule, event):
                await self.enqueue(session, rule, event, f"write:{resource_id}:{etag}")

    @staticmethod
    def verify_secret(rule: AutomationRule, secret: str) -> bool:
        """常数时间比较 webhook 凭据摘要。"""
        if rule.secret_hash is None:
            return False
        digest = hashlib.sha256(secret.encode()).hexdigest()
        return hmac.compare_digest(rule.secret_hash, digest)

    @staticmethod
    def _validate(body: AutomationRuleIn) -> None:
        if body.trigger_type == "webhook" and body.trigger_config:
            raise InvalidPayloadError("webhook trigger_config 必须为空")
        if body.trigger_type == "interval":
            seconds = body.trigger_config.get("seconds")
            if (
                not isinstance(seconds, int)
                or isinstance(seconds, bool)
                or not 60 <= seconds <= 31_536_000
            ):
                raise InvalidPayloadError("interval seconds 必须在 60 到 31536000 之间")
        if body.trigger_type == "cron" and (
            not isinstance(body.trigger_config.get("expression"), str)
            or not isinstance(body.trigger_config.get("timezone", "UTC"), str)
        ):
            raise InvalidPayloadError("cron 需要 expression 和 timezone")
        if body.trigger_type == "cron":
            try:
                ZoneInfo(str(body.trigger_config.get("timezone", "UTC")))
                CronTrigger.from_crontab(str(body.trigger_config["expression"]))
            except (KeyError, ValueError, TypeError) as exc:
                raise InvalidPayloadError("cron expression 或 timezone 无效") from exc
        if body.trigger_type == "on_change":
            components: Any = body.trigger_config.get("components", ["VEVENT", "VTODO"])
            if not isinstance(components, list) or any(
                x not in {"VEVENT", "VTODO"} for x in components
            ):
                raise InvalidPayloadError("on_change 仅支持 VEVENT 和 VTODO")


def next_scheduled_time(rule: AutomationRule, now: datetime) -> datetime | None:
    """根据 interval 或五字段 cron 计算下一次到期；cron 按规则时区与 DST 解释。"""
    if not rule.enabled or rule.trigger_type not in {"interval", "cron"}:
        return None
    if rule.trigger_type == "interval":
        seconds = rule.trigger_config.get("seconds")
        if not isinstance(seconds, int) or isinstance(seconds, bool):
            raise InvalidPayloadError("interval seconds 配置无效")
        return now + timedelta(seconds=seconds)
    timezone = ZoneInfo(str(rule.trigger_config.get("timezone", "UTC")))
    trigger = CronTrigger.from_crontab(str(rule.trigger_config["expression"]), timezone=timezone)
    return cast(datetime | None, trigger.get_next_fire_time(None, now.astimezone(timezone)))
