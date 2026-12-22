"""插件登记和启动装配错误。"""

from __future__ import annotations

import builtins
from collections.abc import Callable
from typing import Any

from meridian.plugins.manifest import PluginOrigin


class PluginLoadError(RuntimeError):
    """插件加载失败。"""

    def __init__(self, message: str, *, plugin_id: str | None = None) -> None:
        super().__init__(message)
        self.plugin_id = plugin_id


class PluginStartupError(PluginLoadError):
    """启动诊断，日志和 CLI 使用宿主提供的 operator_message。"""

    def __init__(
        self,
        message: str,
        *,
        stage: str,
        origin: PluginOrigin | None = None,
        plugin_id: str | None = None,
        detail: PluginLoadError | None = None,
    ) -> None:
        super().__init__(str(detail) if detail is not None else message, plugin_id=plugin_id)
        self.operator_message = message
        self.stage = stage
        self.origin = origin

    def report(self, emit: Callable[..., Any], event: str) -> None:
        """记录定位信息，避免打印插件异常正文及堆栈。"""
        cause = self.__cause__
        cause_type = type(cause)
        emit(
            event,
            error=self.operator_message,
            plugin_id=self.plugin_id,
            origin=self.origin,
            stage=self.stage,
            exception_type=(
                cause_type.__name__
                if cause is not None and getattr(builtins, cause_type.__name__, None) is cause_type
                else None
            ),
        )
