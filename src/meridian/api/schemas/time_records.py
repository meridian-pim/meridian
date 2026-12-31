"""工时记录 REST pydantic 模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

GoalPolarity = Literal["longer", "shorter"]


class TimeRecordCreateIn(BaseModel):
    project_id: int | None = Field(default=None, gt=0, le=2**53 - 1)
    model_config = ConfigDict(extra="forbid")
    description: str = Field(default="")
    started_at: datetime | None = None
    ended_at: datetime | None = None
    linked_resource_id: int | None = None
    goal_polarity: GoalPolarity | None = None
    target_ended_at: datetime | None = None
    target_duration_ms: int | None = Field(default=None, ge=1, le=7 * 24 * 60 * 60 * 1000)

    @model_validator(mode="after")
    def _target_fields(self) -> TimeRecordCreateIn:
        if self.target_ended_at is not None and self.target_duration_ms is not None:
            raise ValueError("target_ended_at 与 target_duration_ms 只能二选一")
        return self


class TimerActionIn(BaseModel):
    """每次操作必须携带读到的版本；切换到已有记录时同时检查目标。"""

    model_config = ConfigDict(extra="forbid")
    action: Literal["pause", "resume", "finish", "restart", "split", "switch", "correct"]
    version: int = Field(ge=1)
    goal_polarity: GoalPolarity | None = None
    target_duration_ms: int | None = Field(default=None, ge=1, le=604800000)
    at: datetime | None = None
    target_id: int | None = Field(default=None, gt=0)
    target_version: int | None = Field(default=None, ge=1)
    description: str | None = None
    linked_resource_id: int | None = Field(default=None, gt=0)


class TimeRecordPatchIn(BaseModel):
    project_id: int | None = Field(default=None, gt=0, le=2**53 - 1)
    project_version: int | None = Field(default=None, ge=0, le=2**53 - 1)
    timer_version: int | None = Field(default=None, ge=1)
    model_config = ConfigDict(extra="forbid")
    description: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    linked_resource_id: int | None = None
    goal_polarity: GoalPolarity | None = None
    target_ended_at: datetime | None = None
    target_duration_ms: int | None = Field(default=None, ge=1, le=7 * 24 * 60 * 60 * 1000)
    reminded_at: datetime | None = None
    overrun_reminded_at: datetime | None = None

    @model_validator(mode="after")
    def _target_fields(self) -> TimeRecordPatchIn:
        if self.target_ended_at is not None and self.target_duration_ms is not None:
            raise ValueError("target_ended_at 与 target_duration_ms 只能二选一")
        return self


class TimeRecordOut(BaseModel):
    project_id: int | None = Field(default=None, gt=0, le=2**53 - 1)
    project_version: int | None = Field(default=None, ge=0, le=2**53 - 1)
    paused: bool = Field(default_factory=bool)
    timer_version: int = Field(default_factory=lambda: 1)
    id: int
    description: str
    started_at: datetime
    ended_at: datetime | None
    linked_resource_id: int | None
    linked_component_type: Literal["VEVENT", "VTODO"] | None
    linked_summary: str | None
    planned_end_at: datetime | None
    goal_polarity: GoalPolarity | None
    target_ended_at: datetime | None
    reminded_at: datetime | None
    overrun_reminded_at: datetime | None
    created_at: datetime
    updated_at: datetime


class CalendarTimeRecordOut(TimeRecordOut):
    """日历窗口专用投影，集合归属由当前资源决定，独立工时没有集合。"""

    linked_collection_id: int | None
    linked_hidden: bool


class TimeRecordTagSummaryOut(BaseModel):
    name: str | None
    seconds: int


class TimeRecordLinkSummaryOut(BaseModel):
    resource_id: int | None
    summary: str | None
    component_type: Literal["VEVENT", "VTODO"] | None
    seconds: int


class TimeRecordSummaryOut(BaseModel):
    start: datetime
    end: datetime
    total_seconds: int
    running_count: int
    by_tag: list[TimeRecordTagSummaryOut] = Field(default_factory=list)
    by_link: list[TimeRecordLinkSummaryOut] = Field(default_factory=list)


class TimerDecisionIn(BaseModel):
    """只接受明确选择和已查看的状态，不让网页改写设备意图。"""

    model_config = ConfigDict(extra="forbid")
    decision: Literal["keep", "apply"]
    revision: str = Field(pattern="^[0-9a-f]{64}$")


class TimerResolutionOut(BaseModel):
    """本人裁决的稳定结果。"""

    decision: Literal["keep", "apply"]
    resolved_at: datetime
    version: int | None
    record_id: int | None


class TimerConflictOut(BaseModel):
    """本人可见的比较信息，不向网页透传插件载荷或凭据。"""

    id: str
    task: str | None
    plugin_id: str
    device_id: str
    action: str
    occurred_at: datetime
    expected_version: int
    reason: str
    blocked: str | None
    revision: str
    resolution: TimerResolutionOut | None


class TimerCurrentOut(BaseModel):
    """当前联动计时及其实际原生段状态。"""

    task: str | None
    state: Literal["running", "paused", "finished", "missing"]
    version: int
    started_at: datetime | None
    ended_at: datetime | None
    plugin_id: str
    device_id: str


class TimerConflictsOut(BaseModel):
    """一页待处理或已处理冲突，共用同一用户的联动现状。"""

    current: TimerCurrentOut | None
    items: list[TimerConflictOut]
    next_after: str | None


class LinkedTimerOut(BaseModel):
    """网页可核对的联动摘要。ID、版本按十进制字符串无损传递。"""

    plugin_id: str
    link_id: str
    peer_id: str
    holder: str
    version: str
    resource_id: str
    task: str | None
    remote: str
    connection: str | None
    state: str
    at: datetime
    started_at: datetime | None
    ended_at: datetime | None
    blocked: str | None


class LinkedTimerAction(BaseModel, extra="forbid", strict=True):
    """仅接受本人已核对的来源、目标和版本，不接收凭据或原生工时编号。"""

    plugin_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    link_id: str = Field(pattern=r"^[a-zA-Z0-9_.:-]{1,128}$")
    peer_id: str = Field(pattern=r"^[1-9][0-9]{0,18}$")
    holder: str = Field(pattern=r"^(meridian|[1-9][0-9]{0,18})$")
    expected_version: str = Field(pattern=r"^[1-9][0-9]{0,18}$")
    resource_id: str = Field(pattern=r"^[1-9][0-9]{0,18}$")
    op_id: str = Field(pattern=r"^[a-zA-Z0-9_.:-]{1,128}$")
    action: Literal["take", "return", "pause", "resume", "finish"]


class LinkedTimerReceipt(BaseModel):
    """人工交接或状态变更的稳定回执。"""

    op_id: str
    version: str
    holder: str
    state: str
