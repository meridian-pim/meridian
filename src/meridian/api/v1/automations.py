"""单用户自动化规则 REST API 与凭据 webhook 入口。"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Request, Response

from meridian.api.deps import ApiSession, ApiUser, client_ip
from meridian.core.rate_limit import get_limiter
from meridian.domain.automations.schemas import (
    AutomationCreatedOut,
    AutomationRuleIn,
    AutomationRuleOut,
    AutomationRunOut,
)
from meridian.domain.automations.service import AutomationService

router = APIRouter(prefix="/automations", tags=["automations"])
_service = AutomationService()


def _output(rule: Any, secret: str | None = None) -> AutomationCreatedOut:
    return AutomationCreatedOut(
        id=rule.id,
        name=rule.name,
        enabled=rule.enabled,
        trigger_type=rule.trigger_type,
        trigger_config=dict(rule.trigger_config),
        match=dict(rule.match),
        script=rule.script,
        version=rule.version,
        next_run_at=None if rule.next_run_at is None else rule.next_run_at.isoformat(),
        webhook_secret=secret,
    )


@router.get("", response_model=list[AutomationRuleOut])
async def list_automations(session: ApiSession, user: ApiUser) -> list[AutomationRuleOut]:
    """稳定列出规则。"""
    return [_output(rule) for rule in await _service.list_rules(session, user.id)]


@router.post("", status_code=201, response_model=AutomationCreatedOut)
async def create_automation(
    body: AutomationRuleIn, session: ApiSession, user: ApiUser
) -> AutomationCreatedOut:
    """创建规则；webhook secret 只在本响应中出现一次。"""
    rule, secret = await _service.create(session, user.id, body)
    return _output(rule, secret)


@router.get("/runs", response_model=list[AutomationRunOut])
async def list_automation_runs(
    rule_id: int, session: ApiSession, user: ApiUser, limit: int = 100
) -> list[AutomationRunOut]:
    """列出规则最近的队列与 job_runs 状态。"""
    return [
        AutomationRunOut.model_validate(row)
        for row in await _service.runs(session, rule_id, user.id, limit)
    ]


@router.get("/{rule_id}", response_model=AutomationRuleOut)
async def get_automation(rule_id: int, session: ApiSession, user: ApiUser) -> AutomationRuleOut:
    """读取规则详情。"""
    return _output(await _service.get(session, rule_id, user.id))


@router.put("/{rule_id}", response_model=AutomationRuleOut)
async def update_automation(
    rule_id: int, body: AutomationRuleIn, session: ApiSession, user: ApiUser
) -> AutomationRuleOut:
    """原子更新规则。"""
    return _output(await _service.update(session, rule_id, user.id, body))


@router.delete("/{rule_id}", status_code=204)
async def delete_automation(rule_id: int, session: ApiSession, user: ApiUser) -> Response:
    """删除规则；队列中的工作会在 handler 读取规则时跳过。"""
    await _service.delete(session, rule_id, user.id)
    return Response(status_code=204)


@router.post("/{rule_id}/run", status_code=202)
async def run_automation(rule_id: int, session: ApiSession, user: ApiUser) -> dict[str, str]:
    """将规则异步投递到 PostgreSQL jobs 队列。"""
    rule = await _service.get(session, rule_id, user.id)
    await _service.enqueue(
        session,
        rule,
        {"source": "manual", "user_id": user.id},
        f"manual:{rule.version}",
    )
    return {"status": "queued"}


@router.post("/webhooks/{rule_id}", status_code=202)
async def automation_webhook(
    rule_id: int,
    body: dict[str, object],
    request: Request,
    session: ApiSession,
    authorization: str | None = Header(default=None),
) -> dict[str, str]:
    """验证 Bearer webhook secret 并入队；webhook 请求不触发会话 CSRF 依赖。"""
    ip = client_ip(request)
    if ip is not None:
        get_limiter(max_per_minute=30, max_failures=10, lockout_seconds=300).check(
            f"automation-webhook|{ip}"
        )
    rule = await _service.get(session, rule_id)
    encoded = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    if len(encoded) > 65_536:
        raise HTTPException(status_code=413, detail="webhook payload too large")
    token = authorization[7:] if authorization and authorization.startswith("Bearer ") else ""
    if (
        not rule.enabled
        or rule.trigger_type != "webhook"
        or not _service.verify_secret(rule, token)
    ):
        raise HTTPException(status_code=401, detail="invalid webhook credential")
    key = hashlib.sha256(encoded).hexdigest()
    await _service.enqueue(session, rule, body, f"webhook:{rule.version}:{key}")
    return {"status": "queued"}
