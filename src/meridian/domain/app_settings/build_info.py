"""镜像构建时应覆盖的版本戳。缺省 ``None``，运行时不得调用 git。

生产镜像没有 git。构建阶段应把本模块的 ``GIT_COMMIT`` / ``BUILD_TIME``
写成字面量（见 Dockerfile 说明），而不是读环境变量或 ``os.environ``。
"""

from __future__ import annotations

GIT_COMMIT: str | None = None
BUILD_TIME: str | None = None
