"""任务 handler 注册表。

与 ``JobDescriptor`` 分开：描述符在 ``core.job_registry``，可执行体在这里。
禁止在模块顶层 import ``jobs.tasks``，以免循环导入。
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING

from meridian.core.errors import UnknownJobError
from meridian.core.job_registry import JobRegistryError

if TYPE_CHECKING:
    from meridian.jobs.context import JobContext

Handler = Callable[["JobContext"], Awaitable[None]]

_HANDLERS: dict[str, Handler] = {}


def register_handler(name: str, handler: Handler) -> None:
    """登记 ``name`` 的执行函数。同一 name 重复登记不同对象则炸。"""
    existing = _HANDLERS.get(name)
    if existing is not None and existing is not handler:
        raise JobRegistryError(f"重复登记 handler {name}")
    _HANDLERS[name] = handler


def discard_handler(name: str) -> None:
    _HANDLERS.pop(name, None)


def get_handler(name: str) -> Handler:
    handler = _HANDLERS.get(name)
    if handler is None:
        raise UnknownJobError(f"未知任务 {name}")
    return handler
