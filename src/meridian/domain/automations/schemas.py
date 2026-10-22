"""自动化 REST 契约与简单匹配条件。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

TriggerType = Literal["manual", "webhook", "on_change", "interval", "cron"]


class AutomationRuleIn(BaseModel):
    """新建或更新自动化规则。"""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    enabled: bool = True
    trigger_type: TriggerType
    trigger_config: dict[str, object] = Field(default_factory=dict)
    match: dict[str, object] = Field(default_factory=dict)
    script: str = Field(min_length=1, max_length=65_536)


class AutomationRuleOut(BaseModel):
    """自动化规则输出；secret 仅创建响应含值。"""

    id: int
    name: str
    enabled: bool
    trigger_type: TriggerType
    trigger_config: dict[str, object]
    match: dict[str, object]
    script: str
    version: int
    next_run_at: str | None = None


class AutomationCreatedOut(AutomationRuleOut):
    """创建结果，webhook 规则首次返回调用凭据。"""

    webhook_secret: str | None = None


class AutomationRunOut(BaseModel):
    """自动化 job 的队列与执行记录摘要。"""

    run_id: int | None
    queue_id: int
    state: str
    status: str | None
    attempt: int
    started_at: str | None
    finished_at: str | None
    error: str | None
