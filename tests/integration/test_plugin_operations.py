"""在真实 PostgreSQL 上验证插件同步、授权和事务边界。"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.config import Settings
from meridian.core.errors import ConflictError, NotFoundError
from meridian.db.models.user import User
from meridian.db.session import (
    create_engine,
    create_session_factory,
    create_unpooled_engine,
    session_scope,
)
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.plugin_settings.service import PluginSettingsService
from meridian.domain.resources.service import queue_after_commit, run_after_commit_hooks
from meridian.plugins.loader import load_plugins, reset_loaded_plugins
from meridian.plugins.operations import (
    PluginInstanceStorage,
    PluginRunStatus,
    PluginUserOperations,
    plugin_session,
)
from meridian.plugins.sdk import PluginUserContext

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _plugins(tmp_path: Path) -> Iterator[None]:
    for plugin_id in ("school", "other"):
        folder = tmp_path / plugin_id
        folder.mkdir()
        (folder / "__init__.py").write_text("def register(ctx):\n    pass\n", encoding="utf-8")
    load_plugins(in_tree_root=tmp_path)
    yield
    reset_loaded_plugins()


async def _user(session: AsyncSession) -> int:
    row = User(username=uuid.uuid4().hex, display_name="test", password_hash="unused")
    session.add(row)
    await session.flush()
    return row.id


async def test_bound_stores_and_run_states_follow_plugin_and_user(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    alice = PluginUserContext(plugin_id="school", user_id=await _user(db_session))
    bob = PluginUserContext(plugin_id="school", user_id=await _user(db_session))
    other = PluginUserContext(plugin_id="other", user_id=alice.user_id)
    alice_ops = PluginUserOperations(alice)
    bob_ops = PluginUserOperations(bob)
    other_ops = PluginUserOperations(other)

    instance = PluginInstanceStorage("school")
    await instance.set(db_session, "cursor", "instance")
    assert await PluginInstanceStorage("other").get(db_session, "cursor") is None
    await instance.delete(db_session, "cursor")
    assert await instance.get(db_session, "cursor") is None

    async def sync(
        session: AsyncSession, user: PluginUserContext, runtime: RuntimeSettings
    ) -> dict[str, int]:
        assert runtime is runtime_settings
        assert user == alice
        await PluginUserOperations(user).storage.set(session, "cursor", "alice")
        return {"updated": 1}

    result = await alice_ops.run_sync(db_session, runtime_settings, sync)
    assert result.last_success_at == result.last_attempt_at
    assert result.error_code is None and result.counts == {"updated": 1}
    assert await bob_ops.get_run_status(db_session) is None
    assert await other_ops.get_run_status(db_session) is None
    assert await alice_ops.storage.get(db_session, "cursor") == "alice"
    assert await bob_ops.storage.get(db_session, "cursor") is None
    assert await other_ops.storage.get(db_session, "cursor") is None

    await PluginSettingsService().set_user_enabled(
        db_session, alice.plugin_id, alice.user_id, enabled=False
    )
    assert await alice_ops.get_run_status(db_session) == result
    with pytest.raises(NotFoundError):
        await alice_ops.storage.get(db_session, "cursor")
    with pytest.raises(NotFoundError):
        await alice_ops.run_sync(db_session, runtime_settings, sync)


async def test_failed_callback_rolls_back_writes_and_records_fixed_error(
    db_session: AsyncSession, runtime_settings: RuntimeSettings, caplog: pytest.LogCaptureFixture
) -> None:
    user = PluginUserContext(plugin_id="school", user_id=await _user(db_session))
    operations = PluginUserOperations(user)
    committed_hooks: list[str] = []

    async def existing_hook() -> None:
        committed_hooks.append("outer")

    async def rolled_back_hook() -> None:
        committed_hooks.append("sync")

    queue_after_commit(db_session, existing_hook)

    async def sync(
        session: AsyncSession, user: PluginUserContext, runtime: RuntimeSettings
    ) -> dict[str, int]:
        del runtime
        await PluginUserOperations(user).storage.set(session, "cursor", "abort")
        queue_after_commit(session, rolled_back_hook)
        raise RuntimeError("sensitive upstream response")

    result = await operations.run_sync(db_session, runtime_settings, sync)
    assert result.error_code == "sync_failed"
    assert result.counts == {} and result.last_success_at is None
    assert "sensitive upstream response" not in caplog.text
    assert await operations.storage.get(db_session, "cursor") is None
    assert await operations.get_run_status(db_session) == result
    await db_session.commit()
    await run_after_commit_hooks(db_session)
    assert committed_hooks == ["outer"]


async def test_independent_phase_times_out_on_outer_transaction_lock(
    integration_settings: Settings, migrated_database: None, runtime_settings: RuntimeSettings
) -> None:
    del migrated_database
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    try:
        async with session_scope(factory) as session:
            user = PluginUserContext(plugin_id="school", user_id=await _user(session))
        operations = PluginUserOperations(user)

        async def sync(
            session: AsyncSession, user: PluginUserContext, runtime: RuntimeSettings
        ) -> dict[str, int]:
            del runtime
            storage = PluginUserOperations(user).storage
            await storage.set(session, "cursor", "outer")
            async with plugin_session(session) as phase:
                await storage.set(phase, "cursor", "independent")
            return {"updated": 1}

        async with asyncio.timeout(10), session_scope(factory) as session:
            result = await operations.run_sync(session, runtime_settings, sync)
            assert result.error_code == "sync_failed"
            assert await operations.storage.get(session, "cursor") is None
        async with session_scope(factory) as session:
            assert await operations.get_run_status(session) == result
    finally:
        await engine.dispose()


async def test_sync_lock_and_independent_phases_use_separate_transactions(
    integration_settings: Settings, migrated_database: None, runtime_settings: RuntimeSettings
) -> None:
    del migrated_database
    engine = create_engine(integration_settings, pool_size=1, max_overflow=0)
    observer = create_unpooled_engine(integration_settings.sqlalchemy_url)
    factory, observer_factory = create_session_factory(engine), create_session_factory(observer)
    phase_committed = asyncio.Event()
    finish = asyncio.Event()
    try:
        async with session_scope(factory) as session:
            user_id = await _user(session)
        operations = PluginUserOperations(PluginUserContext(plugin_id="school", user_id=user_id))

        async def sync(
            session: AsyncSession, user: PluginUserContext, runtime: RuntimeSettings
        ) -> dict[str, int]:
            del runtime
            storage = PluginUserOperations(user).storage
            async with plugin_session(session) as phase:
                await storage.set(phase, "cursor", "early")
            phase_committed.set()
            await finish.wait()
            await storage.set(session, "tail", "rollback")
            raise RuntimeError("last phase failed")

        async def run_first() -> PluginRunStatus:
            async with session_scope(factory) as session:
                return await operations.run_sync(session, runtime_settings, sync)

        async with asyncio.timeout(10), asyncio.TaskGroup() as tasks:
            running = tasks.create_task(run_first())
            await phase_committed.wait()
            async with session_scope(observer_factory) as session:
                assert await operations.storage.get(session, "cursor") == "early"
                with pytest.raises(ConflictError) as busy:
                    await operations.run_sync(session, runtime_settings, sync)
                assert busy.value.detail["reason"] == "plugin_sync_busy"
            finish.set()
            result = await running
        assert result.error_code == "sync_failed"

        async with session_scope(observer_factory) as session:
            assert await operations.storage.get(session, "cursor") == "early"
            assert await operations.storage.get(session, "tail") is None
            assert await operations.get_run_status(session) == result
    finally:
        await engine.dispose()
        await observer.dispose()
