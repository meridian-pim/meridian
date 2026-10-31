"""待办 REST pydantic 模型。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from meridian.api.schemas.common import JsonTemporal, RecurrenceScopeIn, TimeTypeIn
from meridian.api.schemas.events import AlarmComplexityOut, AlarmIn, EventOccurrenceOut

type PriorityBandIn = Literal["high", "medium", "low", "none"]


class TaskCreateIn(BaseModel):
    calendar_id: int
    summary: str = Field(min_length=1)
    time_type: TimeTypeIn | None = None
    dtstart: JsonTemporal | None = None
    due: JsonTemporal | None = None
    tzid: str | None = None
    description: str | None = None
    location: str | None = None
    status: str | None = None
    classification: str | None = None
    rrule: str | None = None
    categories: list[str] = Field(default_factory=list)
    percent_complete: int | None = Field(default=None, ge=0, le=100)
    completed: JsonTemporal | None = None
    priority: int | None = Field(default=None, ge=0, le=9)
    reminder_minutes: int | None = Field(default=None, ge=0)
    alarms: list[AlarmIn] | None = None


class TaskPatchIn(BaseModel):
    summary: str | None = None
    description: str | None = None
    location: str | None = None
    status: str | None = None
    classification: str | None = None
    time_type: TimeTypeIn | None = None
    dtstart: JsonTemporal | None = None
    due: JsonTemporal | None = None
    tzid: str | None = None
    rrule: str | None = None
    categories: list[str] | None = None
    percent_complete: int | None = Field(default=None, ge=0, le=100)
    completed: JsonTemporal | None = None
    priority: int | None = Field(default=None, ge=0, le=9)
    reminder_minutes: int | None = Field(default=None, ge=0)
    alarms: list[AlarmIn] | None = None
    calendar_id: int | None = None
    scope: RecurrenceScopeIn = "all"
    recurrence_id: str | None = None


class TaskOccurrenceOut(EventOccurrenceOut):
    """窗口内待办实例；无日期项起止时间为空，全天项的起止与 due 使用民用日期。"""

    instance_start: str | None  # type: ignore[assignment]
    instance_end: str | None  # type: ignore[assignment]
    undated: bool


class TaskOut(BaseModel):
    """待办主组件详情。"""

    id: int | str
    href: str
    etag: str
    uid: str
    collection_id: int
    component_type: Literal["VTODO"]
    summary: str | None
    description: str | None
    location: str | None
    status: str | None
    classification: str | None
    categories: list[str]
    rrule: str | None
    time_type: TimeTypeIn
    tzid: str | None
    dtstart: str | None
    dtend: str | None
    tags: list[str]
    is_recurring: bool
    undated: bool
    due: str | None
    percent_complete: int | None
    completed: str | None
    priority: int | None
    reminder_minutes: int | None
    alarms: list[AlarmIn] = Field(default_factory=list)
    unsupported_alarm_count: int = 0
    alarm_complexity: AlarmComplexityOut
    raw_data: str
