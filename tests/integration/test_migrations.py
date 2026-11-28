"""Alembic upgrade/downgrade 往返。使用独立数据库，避免打到业务测试 schema。"""

from __future__ import annotations

import os

import pytest
from alembic import command
from sqlalchemy.engine.url import make_url

from meridian.core.config import get_settings
from meridian.db.migrate import alembic_config, downgrade_base, upgrade_head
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


async def _seed_automation_jobs(sqlalchemy_url: str) -> None:
    """在移除迁移前建立自动化规则、队列消息和普通任务记录。"""
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(sqlalchemy_url)
    try:
        async with engine.begin() as connection:
            user_id = (
                await connection.execute(
                    text(
                        "INSERT INTO users (username, display_name, password_hash) "
                        "VALUES ('automation-migration', 'Migration', 'test') RETURNING id"
                    )
                )
            ).scalar_one()
            await connection.execute(
                text(
                    "INSERT INTO automation_rules (user_id, name, trigger_type, script) "
                    "VALUES (:user_id, 'legacy rule', 'manual', 'async def run(event, api): pass')"
                ),
                {"user_id": user_id},
            )
            queue_ids: dict[str, int] = {}
            for job_name in ("automation.execute", "automation.dispatch", "migration.keep"):
                queue_ids[job_name] = (
                    await connection.execute(
                        text("INSERT INTO job_queue (job_name) VALUES (:job_name) RETURNING id"),
                        {"job_name": job_name},
                    )
                ).scalar_one()
                await connection.execute(
                    text(
                        "INSERT INTO job_runs (job_name, queue_id, trigger, status) "
                        "VALUES (:job_name, :queue_id, 'manual', 'succeeded')"
                    ),
                    {"job_name": job_name, "queue_id": queue_ids[job_name]},
                )
    finally:
        await engine.dispose()


async def _job_counts(sqlalchemy_url: str) -> tuple[dict[str, int], dict[str, int]]:
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(sqlalchemy_url)
    try:
        async with engine.connect() as connection:
            queue = await connection.execute(
                text("SELECT job_name, count(*) FROM job_queue GROUP BY job_name")
            )
            runs = await connection.execute(
                text("SELECT job_name, count(*) FROM job_runs GROUP BY job_name")
            )
            return (
                {str(name): int(count) for name, count in queue},
                {str(name): int(count) for name, count in runs},
            )
    finally:
        await engine.dispose()


async def _automation_rule_count(sqlalchemy_url: str) -> int:
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(sqlalchemy_url)
    try:
        async with engine.connect() as connection:
            result = await connection.execute(text("SELECT count(*) FROM automation_rules"))
            return int(result.scalar_one())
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
        assert "automation_rules" not in asyncio.run(_public_tables(migrate_url))
        downgrade_base()
        assert "dav_request_log" not in asyncio.run(_public_tables(migrate_url))
        assert "external_sync_runs" not in asyncio.run(_public_tables(migrate_url))
        assert "automation_rules" not in asyncio.run(_public_tables(migrate_url))

        command.upgrade(alembic_config(sqlalchemy_url=migrate_url), "0038")
        asyncio.run(_seed_automation_jobs(migrate_url))
        upgrade_head()
        assert "dav_request_log" in asyncio.run(_public_tables(migrate_url))
        assert "external_sync_runs" in asyncio.run(_public_tables(migrate_url))
        assert "automation_rules" not in asyncio.run(_public_tables(migrate_url))
        queue, runs = asyncio.run(_job_counts(migrate_url))
        assert "automation.execute" not in queue
        assert "automation.dispatch" not in queue
        assert "automation.execute" not in runs
        assert "automation.dispatch" not in runs
        assert queue["migration.keep"] == 1
        assert runs["migration.keep"] == 1

        command.downgrade(alembic_config(sqlalchemy_url=migrate_url), "0038")
        assert "automation_rules" in asyncio.run(_public_tables(migrate_url))
        assert asyncio.run(_automation_rule_count(migrate_url)) == 0
        queue, runs = asyncio.run(_job_counts(migrate_url))
        assert "automation.execute" not in queue
        assert "automation.dispatch" not in queue
        assert "automation.execute" not in runs
        assert "automation.dispatch" not in runs
        assert queue["migration.keep"] == 1
        assert runs["migration.keep"] == 1

        upgrade_head()
        assert "automation_rules" not in asyncio.run(_public_tables(migrate_url))
    finally:
        os.environ["DATABASE_URL"] = previous
        get_settings.cache_clear()
