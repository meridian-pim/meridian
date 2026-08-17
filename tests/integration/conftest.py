"""集成测试：真实 PostgreSQL，schema 由 Alembic 建立。"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator

import pytest
from sqlalchemy.engine.url import make_url
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.config import Settings, get_settings
from meridian.db.migrate import upgrade_head
from meridian.db.session import create_engine, create_session_factory

pytestmark = pytest.mark.integration


def _test_url() -> str:
    return os.environ.get(
        "DATABASE_URL",
        "postgresql+asyncpg://meridian:meridian@localhost:5432/meridian_test",
    )


@pytest.fixture(scope="session")
def integration_settings() -> Settings:
    get_settings.cache_clear()
    settings = Settings(
        database_url=_test_url(),
        app_secret="0" * 64,
        base_url="https://meridian.test",
        default_tzid="Asia/Shanghai",
        log_format="console",
        log_level="WARNING",
        scheduler_enabled=False,
    )
    os.environ["DATABASE_URL"] = str(settings.database_url)
    os.environ["APP_SECRET"] = settings.app_secret
    get_settings.cache_clear()
    return settings


@pytest.fixture(scope="session")
def migrated_database(integration_settings: Settings) -> None:
    import asyncio

    asyncio.run(ensure_database(str(integration_settings.database_url)))
    upgrade_head()


async def ensure_database(sqlalchemy_url: str) -> None:
    """在 postgres 维护库上 CREATE DATABASE。必须 AUTOCOMMIT，DDL 不能套事务。"""
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    url = make_url(sqlalchemy_url)
    dbname = url.database
    if not dbname:
        raise RuntimeError("DATABASE_URL 缺少数据库名")
    if not all(char.isalnum() or char == "_" for char in dbname):
        raise RuntimeError(f"非法数据库名: {dbname}")
    admin_url = url.set(database="postgres").render_as_string(hide_password=False)
    engine = create_async_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as connection:
            exists = await connection.scalar(
                text("SELECT 1 FROM pg_database WHERE datname = :name"),
                {"name": dbname},
            )
            if not exists:
                await connection.execute(text(f'CREATE DATABASE "{dbname}"'))
    finally:
        await engine.dispose()


@pytest.fixture
async def db_session(
    integration_settings: Settings, migrated_database: None
) -> AsyncIterator[AsyncSession]:
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    async with factory() as session:
        yield session
        await session.rollback()
    await engine.dispose()
