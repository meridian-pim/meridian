"""镜像构建时应覆盖的版本戳。缺省 ``None``，生产镜像没有 git。

构建阶段应把本模块的字面量写成具体值（见 Dockerfile），而不是读环境变量。
解析逻辑在 ``version_info``：有戳用戳，无戳且存在 ``.git`` 时再读 git。
"""

from __future__ import annotations

# 发布标签（如 ``v1.500.0``）；无标签体系时构建可写 ``dev``。
VERSION: str | None = None
# 完整或短 commit；与 ``GIT_COMMIT`` 同义，后者保留给既有调用方。
COMMIT_ID: str | None = None
COMMIT_OFFSET: int | None = None
GIT_COMMIT: str | None = None
BUILD_TIME: str | None = None
