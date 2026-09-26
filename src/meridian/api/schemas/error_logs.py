"""管理端进程错误日志响应模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel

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
