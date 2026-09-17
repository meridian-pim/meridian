"""插件加载失败。启动期 fail-fast，不要静默跳过。"""

from __future__ import annotations


class PluginLoadError(RuntimeError):
    """目录不合法、重复 id、缺少 register、或 register 抛错。"""

    def __init__(self, message: str, *, plugin_id: str | None = None) -> None:
        super().__init__(message)
        self.plugin_id = plugin_id
