"""structlog 配置。

代码中禁止 ``print``（ruff T20）。日志一律结构化，便于在 Apple 兼容性排查时
按 User-Agent、方法、集合过滤。
"""

from __future__ import annotations

import logging
import sys
from typing import Any

import structlog

from meridian.core.config import Settings


def configure_logging(settings: Settings) -> None:
    level = getattr(logging, settings.log_level)

    logging.basicConfig(format="%(message)s", stream=sys.stdout, level=level)
    # SQLAlchemy 的 echo 由 DB_ECHO 控制，这里避免它重复输出
    logging.getLogger("uvicorn.access").handlers = []

    processors: list[Any] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]

    if settings.log_format == "console":
        processors.append(structlog.dev.ConsoleRenderer())
    else:
        processors.append(structlog.processors.JSONRenderer())

    structlog.configure(
        processors=processors,
        wrapper_class=structlog.make_filtering_bound_logger(level),
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    logger: structlog.stdlib.BoundLogger = structlog.get_logger(name)
    return logger


def bind_request_context(**kwargs: Any) -> None:
    """把 request_id 等上下文绑定到当前 asyncio 任务，后续日志自动携带。"""
    structlog.contextvars.bind_contextvars(**kwargs)


def clear_request_context() -> None:
    structlog.contextvars.clear_contextvars()
