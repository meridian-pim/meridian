"""管理端进程错误日志响应模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel

from meridian.api.schemas.common import PageOut

type ErrorLogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
type ErrorLogSource = Literal["system", "plugin"]


class ErrorLogOut(BaseModel):
    id: int
    created_at: datetime
    level: ErrorLogLevel
    logger_name: str
    event: str
    message: str
    source: ErrorLogSource
    plugin_id: str | None
    request_id: str | None
    job_name: str | None
    run_id: int | None
    fields: dict[str, Any]


class CrashSummaryOut(BaseModel):
    """列表不发送堆栈，未知退出时 recorded_at 表示发现时间。"""

    id: UUID
    version: str
    kind: Literal["startup", "runtime", "unknown"]
    recorded_at: datetime
    last_confirmed_at: datetime
    exception_type: str | None


class CrashListOut(PageOut[CrashSummaryOut]):
    """进程记录状态及最近的崩溃摘要。"""

    available: bool
