"""事件 REST pydantic 模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from meridian.api.schemas.common import (
    JsonTemporal,
    RecurrenceScopeIn,
    ResourceWriteOut,
    TimeTypeIn,
)

type AlarmComplexityOut = Literal["none", "simple", "complex"]


class AlarmIn(BaseModel):
    """Supported DISPLAY alarm. Relative offsets are signed minutes from start/end."""

    trigger_type: Literal["relative", "absolute"]
    offset_minutes: int | None = None
    related: Literal["START", "END"] = "START"
    at: datetime | None = None

    @model_validator(mode="after")
    def validate_trigger(self) -> AlarmIn:
        if self.trigger_type == "relative":
            if self.offset_minutes is None or self.at is not None:
                raise ValueError("relative alarm needs offset_minutes and no at")
        elif (
            self.at is None
            or self.at.tzinfo is None
            or self.offset_minutes is not None
            or self.related != "START"
        ):
            raise ValueError("absolute alarm needs timezone-aware at and no offset_minutes")
        return self


class EventCreateIn(BaseModel):
    project_id: int | None = Field(default=None, gt=0, le=2**53 - 1)
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "calendar_id": 1,
                    "summary": "AMC 数论练习 #study",
                    "dtstart": "2026-09-07T09:00:00+08:00",
                    "time_type": "zoned",
                    "dtend": "2026-09-07T10:00:00+08:00",
                    "tzid": "Asia/Shanghai",
                    "categories": ["study"],
                }
            ]
        }
    )
    calendar_id: int
    summary: str = Field(min_length=1)
    dtstart: JsonTemporal
    time_type: TimeTypeIn
    dtend: JsonTemporal | None = None
    tzid: str | None = None
    description: str | None = None
    location: str | None = None
    status: str | None = None
    classification: str | None = None
    rrule: str | None = None
    categories: list[str] = Field(default_factory=list)
    reminder_minutes: int | None = Field(default=None, ge=0)
    alarms: list[AlarmIn] | None = None
    priority: int | None = Field(default=None, ge=0, le=9)


class EventPatchIn(BaseModel):
    project_id: int | None = Field(default=None, gt=0, le=2**53 - 1)
    project_revision: str | None = Field(default=None, max_length=512)
    summary: str | None = None
    description: str | None = None
    location: str | None = None
    status: str | None = None
    classification: str | None = None
    time_type: TimeTypeIn | None = None
    dtstart: JsonTemporal | None = None
    dtend: JsonTemporal | None = None
    tzid: str | None = None
    rrule: str | None = None
    categories: list[str] | None = None
    reminder_minutes: int | None = Field(default=None, ge=0)
    alarms: list[AlarmIn] | None = None
    priority: int | None = Field(default=None, ge=0, le=9)
    calendar_id: int | None = None
    scope: RecurrenceScopeIn = "all"
    recurrence_id: str | None = None


class EventOccurrenceOut(BaseModel):
    """窗口内展开后的事件实例；全天 ``instance_start`` / ``instance_end`` 返回民用日期。"""

    id: int | str
    uid: str | None
    collection_id: int
    recurrence_id: str | None
    instance_start: str
    instance_end: str
    summary: str | None
    status: str | None
    tags: list[str]
    etag: str | None
    location: str | None
    time_type: TimeTypeIn | None
    is_all_day: bool
    tzid: str | None
    is_recurring: bool
    has_alarms: bool
    due: str | None
    priority: int | None
    percent_complete: int | None
    collection_name: str | None
    collection_color: str | None
    overlay: Literal["none", "patch", "hide", "add"] = "none"
    overlay_hidden: bool = False


class EventOut(BaseModel):
    """事件主组件详情。"""

    project_id: int | None = None
    project_revision: str | None = None
    id: int | str
    href: str
    etag: str
    uid: str
    collection_id: int
    component_type: Literal["VEVENT"]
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
    reminder_minutes: int | None
    alarms: list[AlarmIn] = Field(default_factory=list)
    unsupported_alarm_count: int = 0
    priority: int | None
    alarm_complexity: AlarmComplexityOut
    raw_data: str


class RecurrenceSplitOut(BaseModel):
    """this_and_future 拆分后的原系列与新资源。"""

    original: ResourceWriteOut
    created: ResourceWriteOut


type CalendarWriteOut = ResourceWriteOut | RecurrenceSplitOut
