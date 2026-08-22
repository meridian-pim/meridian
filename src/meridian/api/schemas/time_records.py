"""工时记录 REST pydantic 模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class TimeRecordCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: str = Field(default="")
    started_at: datetime | None = None
    ended_at: datetime | None = None
    linked_resource_id: int | None = None


class TimeRecordPatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    linked_resource_id: int | None = None
    reminded_at: datetime | None = None
    overrun_reminded_at: datetime | None = None


class TimeRecordOut(BaseModel):
    id: int
    description: str
    started_at: datetime
    ended_at: datetime | None
    linked_resource_id: int | None
    linked_component_type: Literal["VEVENT", "VTODO"] | None
    linked_summary: str | None
    planned_end_at: datetime | None
    reminded_at: datetime | None
    overrun_reminded_at: datetime | None
    created_at: datetime
    updated_at: datetime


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
