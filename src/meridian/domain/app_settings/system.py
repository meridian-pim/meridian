"""管理端系统信息：数据库、迁移、行数聚合。

事务边界：调用方持有 session。本服务只读，不 flush、不 commit。
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import case, func, select, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from meridian.db.migrate import alembic_config
from meridian.db.models.collection import DavCollection
from meridian.db.models.resource import DavResource
from meridian.db.models.user import User
from meridian.db.models.version import ResourceVersion
from meridian.db.types import ComponentType


@dataclass(frozen=True, slots=True, kw_only=True)
class DatabaseInfo:
    server_version: str
    pool_size: int
    checked_out: int
    size_bytes: int


@dataclass(frozen=True, slots=True, kw_only=True)
class MigrationInfo:
    current: str | None
    head: str | None
    behind: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class DataCounts:
    users: int
    active_users: int
    administrators: int
    resources: int
    tombstones: int
    resource_versions: int
    collections: int
    vevent: int
    vtodo: int
    vcard: int
    vjournal: int


def _pool_usage(engine: AsyncEngine) -> tuple[int, int]:
    pool = engine.sync_engine.pool
    size_fn = getattr(pool, "size", None)
    checked_fn = getattr(pool, "checkedout", None)
    pool_size = int(size_fn()) if callable(size_fn) else 0
    checked_out = int(checked_fn()) if callable(checked_fn) else 0
    return pool_size, checked_out


def _alembic_head() -> str | None:
    return ScriptDirectory.from_config(alembic_config()).get_current_head()


def _current_revision(sync_connection: Connection) -> str | None:
    return MigrationContext.configure(sync_connection).get_current_revision()


class SystemInfoService:
    async def database_info(self, session: AsyncSession, *, engine: AsyncEngine) -> DatabaseInfo:
        """读 PostgreSQL 版本、当前库 ``pg_database_size`` 与进程连接池占用。只读。"""
        row = (
            await session.execute(
                text(
                    "SELECT current_setting('server_version'), pg_database_size(current_database())"
                )
            )
        ).one()
        pool_size, checked_out = _pool_usage(engine)
        return DatabaseInfo(
            server_version=str(row[0]),
            pool_size=pool_size,
            checked_out=checked_out,
            size_bytes=int(row[1]),
        )

    async def migration_info(self, session: AsyncSession) -> MigrationInfo:
        """当前 Alembic revision 与脚本 head。head 读迁移文件，不访问 git。只读。"""
        connection = await session.connection()
        current = await connection.run_sync(_current_revision)
        head = await asyncio.to_thread(_alembic_head)
        behind = current != head
        return MigrationInfo(current=current, head=head, behind=behind)

    async def data_counts(self, session: AsyncSession) -> DataCounts:
        """聚合用户、资源 / tombstone / 历史版本 / 集合数量。只读，不扫 ``raw_data``。"""
        user_row = (
            await session.execute(
                select(
                    func.count().label("users"),
                    func.count().filter(User.is_active.is_(True)).label("active_users"),
                    func.count().filter(User.is_admin.is_(True)).label("administrators"),
                ).where(User.deleted_at.is_(None))
            )
        ).one()
        live = case((DavResource.deleted_at.is_(None), 1), else_=0)
        dead = case((DavResource.deleted_at.is_not(None), 1), else_=0)
        resource_rows = (
            await session.execute(
                select(
                    DavResource.component_type,
                    func.coalesce(func.sum(live), 0),
                    func.coalesce(func.sum(dead), 0),
                ).group_by(DavResource.component_type)
            )
        ).all()
        live_by_type: dict[str, int] = {}
        resources = 0
        tombstones = 0
        for component_type, live_count, dead_count in resource_rows:
            live_n = int(live_count)
            dead_n = int(dead_count)
            resources += live_n
            tombstones += dead_n
            live_by_type[str(component_type)] = live_n

        versions = int(await session.scalar(select(func.count()).select_from(ResourceVersion)) or 0)
        collections = int(
            await session.scalar(
                select(func.count())
                .select_from(DavCollection)
                .where(DavCollection.deleted_at.is_(None))
            )
            or 0
        )
        return DataCounts(
            users=int(user_row.users),
            active_users=int(user_row.active_users),
            administrators=int(user_row.administrators),
            resources=resources,
            tombstones=tombstones,
            resource_versions=versions,
            collections=collections,
            vevent=live_by_type.get(ComponentType.VEVENT, 0),
            vtodo=live_by_type.get(ComponentType.VTODO, 0),
            vcard=live_by_type.get(ComponentType.VCARD, 0),
            vjournal=live_by_type.get(ComponentType.VJOURNAL, 0),
        )
