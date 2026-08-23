"""待办排序预设 REST pydantic 模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict


class TaskSortKeyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    field: Literal["priority", "start", "end"]
    dir: Literal["asc", "desc"]


class TaskSortPresetCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    keys: list[TaskSortKeyIn]
    is_default: bool = False


class TaskSortPresetPatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = None
    keys: list[TaskSortKeyIn] | None = None
    is_default: bool | None = None


class TaskSortPresetOut(BaseModel):
    id: int
    name: str
    keys: list[TaskSortKeyIn]
    is_default: bool
    created_at: datetime
    updated_at: datetime
