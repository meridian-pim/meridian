"""全局测试 fixture。

数据库相关的 fixture（引擎、事务回滚、HTTP client）在 Phase 0 的 0.3/0.6 节补齐。
集成测试使用真实 PostgreSQL，不使用 SQLite 替身 —— 我们重度依赖 tsvector、
tstzrange、JSONB 与部分唯一索引，SQLite 上通过的测试没有意义。
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Callable, Iterator
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.engine.url import make_url
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import FrozenClock
from meridian.core.config import Settings, get_settings
from meridian.dav.client_stats import reset_client_stats
from meridian.db.migrate import upgrade_head
from meridian.db.session import create_engine, create_session_factory
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.app_settings.service import (
    invalidate_snapshot_cache,
    reset_boot_restart_values,
)

FIXTURES = Path(__file__).parent / "fixtures"
TEST_USER_TZID = "Asia/Shanghai"


@pytest.fixture(autouse=True)
def _reset_app_settings_cache() -> Iterator[None]:
    invalidate_snapshot_cache()
    reset_boot_restart_values()
    reset_client_stats()
    yield
    invalidate_snapshot_cache()
    reset_boot_restart_values()
    reset_client_stats()


@pytest.fixture
def settings() -> Iterator[Settings]:
    """不依赖 .env 的确定性配置（仅 Tier 0 / 启动期字段）。"""
    get_settings.cache_clear()
    yield Settings(
        _env_file=None,
        database_url="postgresql+asyncpg://meridian:meridian@localhost:5432/meridian_test",
        app_secret="0" * 64,
        base_url="https://meridian.test",
        scheduler_tzid=TEST_USER_TZID,
        log_format="console",
        log_level="DEBUG",
        scheduler_enabled=False,
        db_preflight=False,
    )
    get_settings.cache_clear()


@pytest.fixture
def runtime_settings() -> RuntimeSettings:
    """描述符默认值快照。测试里改窗口/限流用 ``dataclasses.replace``。"""
    return RuntimeSettings.defaults()


@pytest.fixture
def frozen_clock() -> FrozenClock:
    """固定在 2026-08-17 10:45 +08:00 —— 与 README 里 Widget 示意图一致。"""
    return FrozenClock(datetime(2026, 8, 17, 10, 45, tzinfo=ZoneInfo("Asia/Shanghai")))


@pytest.fixture
def ics_fixture() -> Callable[[str], bytes]:
    """按文件名读取 tests/fixtures/ics 下的样本，保留原始 CRLF。"""

    def _read(name: str) -> bytes:
        return (FIXTURES / "ics" / name).read_bytes()

    return _read


@pytest.fixture
def vcf_fixture() -> Callable[[str], bytes]:
    def _read(name: str) -> bytes:
        return (FIXTURES / "vcf" / name).read_bytes()

    return _read


def _test_url() -> str:
    return os.environ.get(
        "DATABASE_URL",
        "postgresql+asyncpg://meridian:meridian@localhost:5432/meridian_test",
    )


@pytest.fixture(scope="session")
def integration_settings() -> Settings:
    get_settings.cache_clear()
    settings = Settings(
        _env_file=None,
        database_url=_test_url(),
        app_secret="0" * 64,
        base_url="https://meridian.test",
        scheduler_tzid=TEST_USER_TZID,
        log_format="console",
        log_level="WARNING",
        scheduler_enabled=False,
        db_preflight=True,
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


async def wipe_public_schema(sqlalchemy_url: str) -> None:
    """DROP SCHEMA public CASCADE 后重建。仅用于独立预检/向导测试库。"""
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(sqlalchemy_url, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as connection:
            await connection.execute(text("DROP SCHEMA public CASCADE"))
            await connection.execute(text("CREATE SCHEMA public"))
            await connection.execute(text("GRANT ALL ON SCHEMA public TO CURRENT_USER"))
            await connection.execute(text("GRANT ALL ON SCHEMA public TO public"))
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
