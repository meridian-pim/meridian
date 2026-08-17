"""Alembic upgrade/downgrade 往返。使用独立数据库，避免打到业务测试 schema。"""

from __future__ import annotations

import os

import pytest
from sqlalchemy.engine.url import make_url

from meridian.core.config import get_settings
from meridian.db.migrate import downgrade_base, upgrade_head
from tests.integration.conftest import ensure_database

pytestmark = pytest.mark.integration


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
        downgrade_base()
        upgrade_head()
    finally:
        os.environ["DATABASE_URL"] = previous
        get_settings.cache_clear()
