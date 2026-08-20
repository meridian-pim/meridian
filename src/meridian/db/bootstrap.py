"""启动前数据库预检：空库建表，不完整则拒绝启动。"""

from __future__ import annotations

import asyncio
from enum import StrEnum

from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.engine import Connection

import meridian.db.models as _models  # noqa: F401
from meridian.core.config import Settings
from meridian.core.logging import get_logger
from meridian.db.base import Base
from meridian.db.migrate import alembic_config, upgrade_head

log = get_logger(__name__)

ALEMBIC_TABLE = "alembic_version"


class DatabaseState(StrEnum):
    EMPTY = "empty"
    READY = "ready"
    BEHIND = "behind"
    INCOMPLETE = "incomplete"


class DatabaseBootstrapError(Exception):
    """启动前数据库预检失败。不是领域异常，不进 REST。"""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def expected_app_tables() -> frozenset[str]:
    """ORM 登记的应用表（不含 ``alembic_version``）。"""
    return frozenset(Base.metadata.tables)


def classify(
    tables: set[str],
    current: str | None,
    head: str | None,
) -> DatabaseState:
    """根据 public 表名与 Alembic revision 判断库状态。不访问数据库。"""
    present_app = tables & expected_app_tables()
    has_alembic = ALEMBIC_TABLE in tables

    if not present_app and not has_alembic:
        return DatabaseState.EMPTY

    if current is None or head is None:
        return DatabaseState.INCOMPLETE

    if current != head:
        return DatabaseState.BEHIND

    missing = expected_app_tables() - tables
    if missing:
        return DatabaseState.INCOMPLETE
    return DatabaseState.READY


def alembic_head() -> str | None:
    return ScriptDirectory.from_config(alembic_config()).get_current_head()


def _public_tables(sync_connection: Connection) -> set[str]:
    rows = sync_connection.execute(
        text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
    )
    return {str(row[0]) for row in rows}


def _inspect(sync_connection: Connection) -> tuple[set[str], str | None]:
    tables = _public_tables(sync_connection)
    if ALEMBIC_TABLE not in tables:
        return tables, None
    current = MigrationContext.configure(sync_connection).get_current_revision()
    return tables, current


def _connect_error_message(exc: BaseException) -> str:
    return f"无法连接数据库，请检查 DATABASE_URL（不会自动创建数据库）。 原因：{exc}"


async def prepare_database(settings: Settings) -> DatabaseState:
    """检查并在空库上执行 ``upgrade head``。不完整则抛 ``DatabaseBootstrapError``。"""
    from meridian.db.session import create_bootstrap_engine

    engine = create_bootstrap_engine(settings)
    url = settings.sqlalchemy_url
    try:
        try:
            async with engine.connect() as connection:
                tables, current = await connection.run_sync(_inspect)
        except DatabaseBootstrapError:
            raise
        except Exception as exc:
            raise DatabaseBootstrapError(_connect_error_message(exc)) from exc

        head = alembic_head()
        state = classify(tables, current, head)

        if state is DatabaseState.EMPTY:
            log.info("meridian.bootstrap.migrate_empty")
            try:
                await asyncio.to_thread(upgrade_head, sqlalchemy_url=url)
            except Exception as exc:
                raise DatabaseBootstrapError(f"空库建表失败：{exc}") from exc
            return DatabaseState.READY

        if state is DatabaseState.INCOMPLETE:
            raise DatabaseBootstrapError(
                "数据库不完整：存在部分表或迁移记录，但与当前版本不一致。"
                "请修复或换一个空库，不要手工改表。"
            )

        if state is DatabaseState.BEHIND:
            if settings.auto_migrate:
                log.info("meridian.bootstrap.auto_migrate", current=current, head=head)
                try:
                    await asyncio.to_thread(upgrade_head, sqlalchemy_url=url)
                except Exception as exc:
                    raise DatabaseBootstrapError(f"自动迁移失败：{exc}") from exc
                return DatabaseState.READY
            raise DatabaseBootstrapError(
                "数据库落后于当前版本。请运行 `meridian migrate`，或设置 AUTO_MIGRATE=true。"
            )

        return DatabaseState.READY
    finally:
        await engine.dispose()
