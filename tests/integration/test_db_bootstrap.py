"""启动预检：独立库，避免打到 meridian_test。"""

from __future__ import annotations

import asyncio
import os
from collections.abc import Iterator

import pytest
from sqlalchemy import text
from sqlalchemy.engine.url import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from meridian.core.config import Settings, get_settings
from meridian.db.bootstrap import DatabaseBootstrapError, prepare_database
from meridian.db.migrate import downgrade, upgrade_head
from tests.conftest import ensure_database, wipe_public_schema

pytestmark = pytest.mark.integration

_BOOTSTRAP_DB = "meridian_bootstrap_test"


def _bootstrap_url() -> str:
    url = make_url(os.environ["DATABASE_URL"])
    return url.set(database=_BOOTSTRAP_DB).render_as_string(hide_password=False)


def _settings(*, auto_migrate: bool) -> Settings:
    return Settings(
        database_url=_bootstrap_url(),
        app_secret="0" * 64,
        auto_migrate=auto_migrate,
        scheduler_enabled=False,
        db_preflight=True,
        log_format="console",
        log_level="WARNING",
    )


async def _public_tables(sqlalchemy_url: str) -> set[str]:
    engine = create_async_engine(sqlalchemy_url)
    try:
        async with engine.connect() as connection:
            rows = await connection.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
            )
            return {str(row[0]) for row in rows}
    finally:
        await engine.dispose()


async def _drop_table(sqlalchemy_url: str, name: str) -> None:
    engine = create_async_engine(sqlalchemy_url, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as connection:
            await connection.execute(text(f'DROP TABLE IF EXISTS "{name}" CASCADE'))
    finally:
        await engine.dispose()


@pytest.fixture
def bootstrap_db(integration_settings: Settings) -> Iterator[str]:
    del integration_settings
    url = _bootstrap_url()
    asyncio.run(ensure_database(url))
    asyncio.run(wipe_public_schema(url))
    previous = os.environ["DATABASE_URL"]
    os.environ["DATABASE_URL"] = url
    get_settings.cache_clear()
    try:
        yield url
    finally:
        os.environ["DATABASE_URL"] = previous
        get_settings.cache_clear()


def test_empty_database_is_migrated(bootstrap_db: str) -> None:
    asyncio.run(prepare_database(_settings(auto_migrate=False)))
    tables = asyncio.run(_public_tables(bootstrap_db))
    assert "users" in tables
    assert "app_settings" in tables
    assert "alembic_version" in tables


def test_incomplete_database_is_rejected(bootstrap_db: str) -> None:
    upgrade_head(sqlalchemy_url=bootstrap_db)
    asyncio.run(_drop_table(bootstrap_db, "dav_client_stats"))
    with pytest.raises(DatabaseBootstrapError, match="不完整"):
        asyncio.run(prepare_database(_settings(auto_migrate=False)))


def test_behind_database_rejected_unless_auto_migrate(bootstrap_db: str) -> None:
    upgrade_head(sqlalchemy_url=bootstrap_db)
    downgrade("-1", sqlalchemy_url=bootstrap_db)
    with pytest.raises(DatabaseBootstrapError, match="落后"):
        asyncio.run(prepare_database(_settings(auto_migrate=False)))
    asyncio.run(prepare_database(_settings(auto_migrate=True)))
    tables = asyncio.run(_public_tables(bootstrap_db))
    assert "dav_client_stats" in tables
