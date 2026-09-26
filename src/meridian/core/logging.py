"""structlog 配置。

代码中禁止 ``print``（ruff T20）。日志一律结构化，便于在 Apple 兼容性排查时
按 User-Agent、方法、集合过滤。

达到 ``logging.error_log_level`` 的事件额外写入 ``error_log``（失败不影响调用方）。
"""

from __future__ import annotations

import asyncio
import contextvars
import logging
import sys
from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

_LEVEL_NUMBERS: dict[str, int] = {
    "debug": logging.DEBUG,
    "info": logging.INFO,
    "warning": logging.WARNING,
    "warn": logging.WARNING,
    "error": logging.ERROR,
    "critical": logging.CRITICAL,
    "fatal": logging.CRITICAL,
}

_RESERVED_FIELD_KEYS = frozenset(
    {
        "level",
        "logger",
        "logger_name",
        "event",
        "timestamp",
        "exception",
        "exc_info",
        "stack",
        "source",
        "plugin_id",
        "request_id",
        "job_name",
        "run_id",
        "message",
        "_record",
        "_from_structlog",
    }
)

_error_log_level_num: int = logging.ERROR
_session_factory: async_sessionmaker[AsyncSession] | None = None
_in_persist: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "meridian_error_log_persist", default=False
)
_pending_tasks: set[asyncio.Task[None]] = set()

_stdlib_log = logging.getLogger("meridian.error_log.sink")


def bind_error_log_session_factory(factory: async_sessionmaker[AsyncSession] | None) -> None:
    """应用启动时绑定；停机传 ``None``。未绑定则只打 stdout，不写库。"""
    global _session_factory
    _session_factory = factory


def configure_logging(
    *,
    log_level: str,
    log_format: str,
    error_log_level: str = "ERROR",
) -> None:
    """按级别与格式配置（或热重载）structlog。

    ``cache_logger_on_first_use=False``，否则首次 get_logger 之后改配置不生效。
    ``error_log_level`` 只影响入库阈值，不影响 stdout。
    """
    global _error_log_level_num
    level = getattr(logging, log_level.upper())
    _error_log_level_num = getattr(logging, error_log_level.upper(), logging.ERROR)

    root = logging.getLogger()
    if not root.handlers:
        logging.basicConfig(format="%(message)s", stream=sys.stdout, level=level)
    else:
        root.setLevel(level)
        for handler in root.handlers:
            handler.setLevel(level)
    # SQLAlchemy 的 echo 由 db.echo 控制，这里避免 uvicorn access 重复输出
    logging.getLogger("uvicorn.access").handlers = []

    processors: list[Any] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        _error_log_persist_processor,
    ]

    if log_format == "console":
        processors.append(structlog.dev.ConsoleRenderer())
    else:
        processors.append(structlog.processors.JSONRenderer())

    structlog.reset_defaults()
    structlog.configure(
        processors=processors,
        wrapper_class=structlog.make_filtering_bound_logger(level),
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=False,
    )


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    logger: structlog.stdlib.BoundLogger = structlog.get_logger(name)
    return logger


def bind_request_context(**kwargs: Any) -> None:
    """把 request_id 等上下文绑定到当前 asyncio 任务，后续日志自动携带。"""
    structlog.contextvars.bind_contextvars(**kwargs)


def clear_request_context() -> None:
    structlog.contextvars.clear_contextvars()


def _level_number(level: object) -> int | None:
    if isinstance(level, int):
        return level
    if isinstance(level, str):
        return _LEVEL_NUMBERS.get(level.lower())
    return None


def _jsonable(value: object) -> object:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    return str(value)


def _coerce_optional_str(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _coerce_optional_int(value: object) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _resolve_source_and_plugin(
    event_dict: dict[str, Any],
) -> tuple[str, str | None]:
    plugin_id = _coerce_optional_str(event_dict.get("plugin_id"))
    raw_source = _coerce_optional_str(event_dict.get("source"))
    if plugin_id is None:
        job_name = _coerce_optional_str(event_dict.get("job_name"))
        if job_name is not None:
            from meridian.plugins.names import plugin_id_from_job_name

            plugin_id = plugin_id_from_job_name(job_name)
    if raw_source in ("system", "plugin"):
        source = raw_source
    elif plugin_id is not None:
        source = "plugin"
    else:
        source = "system"
    return source, plugin_id


def _error_log_persist_processor(
    logger: Any, method_name: str, event_dict: dict[str, Any]
) -> dict[str, Any]:
    """达到阈值则异步写 ``error_log``；始终原样返回 event_dict（stdout 不变）。"""
    del logger, method_name
    if _in_persist.get() or _session_factory is None:
        return event_dict
    level_num = _level_number(event_dict.get("level"))
    if level_num is None or level_num < _error_log_level_num:
        return event_dict

    level = str(event_dict.get("level", "error")).upper()
    if level == "WARN":
        level = "WARNING"
    source, plugin_id = _resolve_source_and_plugin(event_dict)
    logger_name = str(event_dict.get("logger") or event_dict.get("logger_name") or "")
    event = str(event_dict.get("event") or "")
    message = str(event_dict.get("exception") or event_dict.get("message") or "")
    fields = {
        str(key): _jsonable(value)
        for key, value in event_dict.items()
        if key not in _RESERVED_FIELD_KEYS
    }
    payload = {
        "level": level,
        "logger_name": logger_name,
        "event": event,
        "message": message,
        "source": source,
        "plugin_id": plugin_id,
        "request_id": _coerce_optional_str(event_dict.get("request_id")),
        "job_name": _coerce_optional_str(event_dict.get("job_name")),
        "run_id": _coerce_optional_int(event_dict.get("run_id")),
        "fields": fields,
    }
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return event_dict
    task = loop.create_task(_persist_error_log(payload))
    _pending_tasks.add(task)
    task.add_done_callback(_pending_tasks.discard)
    return event_dict


async def _persist_error_log(payload: dict[str, Any]) -> None:
    factory = _session_factory
    if factory is None:
        return
    from meridian.db.session import session_scope
    from meridian.domain.error_log.service import ErrorLogService

    token = _in_persist.set(True)
    try:
        async with session_scope(factory) as session:
            await ErrorLogService().record(session, **payload)
    except Exception as exc:
        _stdlib_log.warning("meridian.error_log.persist_failed error=%s", exc)
    finally:
        _in_persist.reset(token)


async def flush_pending_error_logs() -> None:
    """测试用：等待已调度的 persist 任务结束。"""
    await asyncio.sleep(0)
    pending = list(_pending_tasks)
    if pending:
        await asyncio.gather(*pending, return_exceptions=True)
