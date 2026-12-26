"""在独立临时数据库验证带旧数据的 0035 升级。"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Iterator

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.engine.url import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from meridian.core.config import Settings
from meridian.db.migrate import alembic_config, upgrade_head

pytestmark = [pytest.mark.integration, pytest.mark.slow]


@pytest.fixture
def migration_database(integration_settings: Settings) -> Iterator[str]:
    """创建随机名称的独立数据库，测试结束只删除本次创建的数据库。"""
    url = make_url(str(integration_settings.database_url))
    name = f"meridian_migration_{uuid.uuid4().hex}"
    admin_url = url.set(database="postgres").render_as_string(hide_password=False)
    test_url = url.set(database=name).render_as_string(hide_password=False)

    async def execute_admin(sql: str) -> None:
        engine = create_async_engine(admin_url, isolation_level="AUTOCOMMIT")
        try:
            async with engine.connect() as connection:
                await connection.execute(text(sql))
        finally:
            await engine.dispose()

    # 不复用已有数据库：名称冲突时 CREATE 失败，绝不删除或修改现有库。
    asyncio.run(execute_admin(f'CREATE DATABASE "{name}"'))
    try:
        yield test_url
    finally:
        asyncio.run(execute_admin(f'DROP DATABASE "{name}"'))


async def _seed_0035(url: str) -> None:
    engine = create_async_engine(url)
    try:
        async with engine.begin() as connection:
            user_id = await connection.scalar(
                text(
                    "INSERT INTO users (username, display_name, password_hash, locale_preference) "
                    "VALUES ('migration-user', '迁移用户', 'hash', 'zh-CN') RETURNING id"
                )
            )
            collection_id = await connection.scalar(
                text(
                    "INSERT INTO dav_collections (user_id, type, slug, name) "
                    "VALUES (:user_id, 'calendar', 'work', '工作') RETURNING id"
                ),
                {"user_id": user_id},
            )
            await connection.execute(
                text(
                    "INSERT INTO dav_resources "
                    "(collection_id, href, uid, component_type, raw_data, content_type, "
                    "etag, content_hash, size_bytes) "
                    "VALUES (:collection_id, 'event.ics', 'event-1', 'VEVENT', 'event content', "
                    "'text/calendar', 'etag-1', 'hash-1', 13)"
                ),
                {"collection_id": collection_id},
            )
            await connection.execute(
                text(
                    "INSERT INTO external_sources (user_id, name, kind, base_url) "
                    "VALUES (:user_id, 'legacy source', 'caldav', 'https://example.test/dav')"
                ),
                {"user_id": user_id},
            )
            await connection.execute(
                text(
                    "INSERT INTO dav_credentials (user_id, label, password_hash) "
                    "VALUES (:user_id, 'old device', 'credential-hash')"
                ),
                {"user_id": user_id},
            )
            await connection.execute(
                text(
                    "INSERT INTO automation_rules (user_id, name, trigger_type, script) "
                    "VALUES (:user_id, 'legacy rule', 'manual', 'pass')"
                ),
                {"user_id": user_id},
            )
            for name in (
                "automation.execute",
                "automation.dispatch",
                "automation.execute.extra",
                "sync",
            ):
                queue_id = await connection.scalar(
                    text("INSERT INTO job_queue (job_name) VALUES (:name) RETURNING id"),
                    {"name": name},
                )
                await connection.execute(
                    text(
                        "INSERT INTO job_runs (job_name, queue_id, trigger, status) "
                        "VALUES (:name, :queue_id, 'manual', 'succeeded')"
                    ),
                    {"name": name, "queue_id": queue_id},
                )
    finally:
        await engine.dispose()


async def _snapshot(url: str) -> dict[str, object]:
    engine = create_async_engine(url)
    try:
        async with engine.connect() as connection:
            queries = {
                "revision": "SELECT version_num FROM alembic_version",
                "user": "SELECT username, display_name, password_hash, locale_preference, sync_settings FROM users",
                "collection": "SELECT slug, name FROM dav_collections",
                "resource": "SELECT href, uid, raw_data, etag, content_hash, generation FROM dav_resources",
                "source": "SELECT name, base_url, conflict_policy, encrypted_url, target_collection_id FROM external_sources",
                "credential": "SELECT label, password_hash, expires_at FROM dav_credentials",
                "queue": "SELECT job_name FROM job_queue ORDER BY job_name",
                "runs": "SELECT job_name, queue_id IS NOT NULL FROM job_runs ORDER BY job_name",
                "automation_table": "SELECT to_regclass('public.automation_rules')::text",
                "overlay_table": "SELECT to_regclass('public.calendar_overlay_undo')::text",
            }
            return {
                key: [tuple(row) for row in (await connection.execute(text(query)))]
                for key, query in queries.items()
            }
    finally:
        await engine.dispose()


def test_upgrade_nonempty_0035_to_head_is_repeatable(migration_database: str) -> None:
    """旧业务记录保留，只有约定的自动化记录被移除。"""
    command.upgrade(alembic_config(sqlalchemy_url=migration_database), "0035")
    asyncio.run(_seed_0035(migration_database))
    upgrade_head(sqlalchemy_url=migration_database)
    actual = asyncio.run(_snapshot(migration_database))
    assert actual == {
        "revision": [(ScriptDirectory.from_config(alembic_config()).get_current_head(),)],
        "user": [("migration-user", "迁移用户", "hash", "zh-CN", {})],
        "collection": [("work", "工作")],
        "resource": [("event.ics", "event-1", "event content", "etag-1", "hash-1", 0)],
        "source": [("legacy source", "https://example.test/dav", "skip", None, None)],
        "credential": [("old device", "credential-hash", None)],
        "queue": [("automation.execute.extra",), ("sync",)],
        "runs": [("automation.execute.extra", True), ("sync", True)],
        "automation_table": [(None,)],
        "overlay_table": [("calendar_overlay_undo",)],
    }
    upgrade_head(sqlalchemy_url=migration_database)
    assert asyncio.run(_snapshot(migration_database)) == actual
