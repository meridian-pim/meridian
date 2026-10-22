"""Alembic upgrade/downgrade 往返。使用独立数据库，避免打到业务测试 schema。"""

from __future__ import annotations

import os

import pytest
from sqlalchemy.engine.url import make_url

from meridian.core.config import get_settings
from meridian.db.migrate import downgrade_base, upgrade_head
from tests.conftest import ensure_database

pytestmark = pytest.mark.integration


async def _public_tables(sqlalchemy_url: str) -> set[str]:
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(sqlalchemy_url)
    try:
        async with engine.connect() as connection:
            rows = await connection.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
            )
            return {str(row[0]) for row in rows}
    finally:
        await engine.dispose()


@pytest.mark.slow
def test_alembic_upgrade_downgrade_upgrade(integration_settings: object) -> None:
    import asyncio

    url = make_url(os.environ["DATABASE_URL"])
    migrate_url = url.set(database="meridian_migrate_test").render_as_string(hide_password=False)
    asyncio.run(ensure_database(migrate_url))
    previous = os.environ["DATABASE_URL"]
    os.environ["DATABASE_URL"] = migrate_url
    get_settings.cache_clear()
    try:
        upgrade_head()
        assert "dav_request_log" in asyncio.run(_public_tables(migrate_url))
        assert "external_sync_runs" in asyncio.run(_public_tables(migrate_url))
        assert "automation_rules" in asyncio.run(_public_tables(migrate_url))
        downgrade_base()
        assert "dav_request_log" not in asyncio.run(_public_tables(migrate_url))
        assert "external_sync_runs" not in asyncio.run(_public_tables(migrate_url))
        assert "automation_rules" not in asyncio.run(_public_tables(migrate_url))
        upgrade_head()
        assert "dav_request_log" in asyncio.run(_public_tables(migrate_url))
        assert "external_sync_runs" in asyncio.run(_public_tables(migrate_url))
        assert "automation_rules" in asyncio.run(_public_tables(migrate_url))
    finally:
        os.environ["DATABASE_URL"] = previous
        get_settings.cache_clear()
