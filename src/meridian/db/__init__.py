"""持久化层：ORM 模型、会话管理、Alembic 迁移。

只有 ``domain`` 的 repository 可以 import 本包。
Interface Adapter 层（``dav`` / ``api`` / ``mcp`` / ``web``）**禁止** import 本包。
"""

from meridian.db.base import Base
from meridian.db.session import create_engine, create_session_factory, session_scope

__all__ = ["Base", "create_engine", "create_session_factory", "session_scope"]
