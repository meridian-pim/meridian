"""MCP 适配层，挂载在 ``/mcp``。

独立的 Domain Layer Adapter：**不允许直接访问 PostgreSQL**。
本包下不应出现任何 ``sqlalchemy`` 或 ``meridian.db`` 的 import
（Phase 7 的验收标准之一就是审计这一点）。
"""
