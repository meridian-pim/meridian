"""插件存储在真实 PostgreSQL 上的隔离和事务验证。"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.db.models.user import User
from meridian.domain.plugin_settings.storage import PluginStorageService

pytestmark = pytest.mark.integration


async def _user(session: AsyncSession) -> User:
    user = User(username=uuid.uuid4().hex, display_name="test", password_hash="unused")
    session.add(user)
    await session.flush()
    return user


async def test_storage_isolation_upsert_delete_and_null(db_session: AsyncSession) -> None:
    user_a, user_b = await _user(db_session), await _user(db_session)
    a, b = PluginStorageService("school"), PluginStorageService("other")
    await a.set_instance(db_session, "cursor", {"v": 1})
    await b.set_instance(db_session, "cursor", {"v": 2})
    await a.set_user(db_session, user_a.id, "cursor", "a")
    await a.set_user(db_session, user_b.id, "cursor", "b")
    await b.set_user(db_session, user_a.id, "cursor", "other")
    assert await a.get_instance(db_session, "cursor") == {"v": 1}
    assert await b.get_instance(db_session, "cursor") == {"v": 2}
    assert await a.get_user(db_session, user_a.id, "cursor") == "a"
    assert await a.get_user(db_session, user_b.id, "cursor") == "b"
    assert await b.get_user(db_session, user_a.id, "cursor") == "other"
    assert await b.get_user(db_session, user_b.id, "cursor", "missing") == "missing"
    await a.set_user(db_session, user_a.id, "cursor", None)
    assert await a.get_user(db_session, user_a.id, "cursor", "missing") is None
    await a.delete_user(db_session, user_a.id, "cursor")
    await a.delete_instance(db_session, "cursor")
    assert await a.get_user(db_session, user_a.id, "cursor", "missing") == "missing"
    assert await a.get_user(db_session, user_b.id, "cursor") == "b"
    assert await b.get_instance(db_session, "cursor") == {"v": 2}


async def test_run_state_isolation_and_success_failure(db_session: AsyncSession) -> None:
    user_a, user_b = await _user(db_session), await _user(db_session)
    a, b = PluginStorageService("school"), PluginStorageService("other")
    await a.record_run(db_session, user_a.id, success=True, counts={"created": 3})
    state = await a.get_run_state(db_session, user_a.id)
    assert state is not None and state.last_success_at is not None
    success_time = state.last_success_at
    await a.record_run(db_session, user_a.id, success=False, error_code="upstream_error")
    state = await a.get_run_state(db_session, user_a.id)
    assert state is not None and state.last_success_at == success_time
    assert state.error_code == "upstream_error" and state.counts == {}
    assert await a.get_run_state(db_session, user_b.id) is None
    assert await b.get_run_state(db_session, user_a.id) is None
    await a.record_run(db_session, user_a.id, success=True, counts={"updated": 1})
    state = await a.get_run_state(db_session, user_a.id)
    assert state is not None and state.error_code is None and state.counts == {"updated": 1}


async def test_user_removal_cascades_storage_and_state(db_session: AsyncSession) -> None:
    user = await _user(db_session)
    user_id = user.id
    service = PluginStorageService("school")
    await service.set_user(db_session, user_id, "cursor", 1)
    await service.record_run(db_session, user_id, success=True)
    await db_session.execute(delete(User).where(User.id == user_id))
    db_session.expire_all()
    assert await service.get_user(db_session, user_id, "cursor") is None
    assert await service.get_run_state(db_session, user_id) is None


async def test_invalid_inputs_are_rejected(db_session: AsyncSession) -> None:
    with pytest.raises(ValueError):
        PluginStorageService("../school")
    service = PluginStorageService("school")
    for key in ("", "a/b", "x" * 129):
        with pytest.raises(ValueError):
            await service.set_instance(db_session, key, 1)
    for value in (float("nan"), {"x": "x" * 65536}, object()):
        with pytest.raises(ValueError):
            await service.set_instance(db_session, "key", value)
    with pytest.raises(ValueError):
        await service.get_user(db_session, 0, "key")
    with pytest.raises(ValueError):
        await service.record_run(db_session, 1, success=False, error_code="secret: text")
    with pytest.raises(ValueError):
        await service.record_run(db_session, 1, success=True, counts={"created": -1})


async def test_changes_follow_caller_rollback(db_session: AsyncSession) -> None:
    user = await _user(db_session)
    service = PluginStorageService("school")
    nested = await db_session.begin_nested()
    await service.set_user(db_session, user.id, "cursor", 5)
    await service.record_run(db_session, user.id, success=True)
    await nested.rollback()
    assert await service.get_user(db_session, user.id, "cursor") is None
    assert await service.get_run_state(db_session, user.id) is None


async def test_invalid_json_does_not_poison_transaction(db_session: AsyncSession) -> None:
    service = PluginStorageService("school")
    user = await _user(db_session)
    invalid_values = [
        {1: "number", "1": "string"},
        {"nested": [{"valid": {2: "invalid"}}]},
        {"nested": ["bad\x00value"]},
        {"nested": {"bad\x00key": "value"}},
    ]
    for invalid in invalid_values:
        with pytest.raises(ValueError):
            await service.set_user(db_session, user.id, "cursor", invalid)
    await service.set_user(db_session, user.id, "cursor", {"ok": "after errors"})
    assert await service.get_user(db_session, user.id, "cursor") == {"ok": "after errors"}


async def test_run_time_uses_statement_time_and_rejects_stale_update(
    db_session: AsyncSession,
) -> None:
    from sqlalchemy import text

    user = await _user(db_session)
    service = PluginStorageService("school")
    # 用户创建已开启事务；记录时间仍应晚于事务开始时间。
    await db_session.execute(text("SELECT pg_sleep(0.02)"))
    await service.record_run(db_session, user.id, success=True, counts={"created": 1})
    state = await service.get_run_state(db_session, user.id)
    transaction_start = await db_session.scalar(text("SELECT transaction_timestamp()"))
    assert state is not None and state.last_attempt_at > transaction_start

    # 模拟已经提交的较新结果，较早完成的写入不能覆盖它。
    await db_session.execute(
        text("""
        UPDATE user_plugin_run_states
        SET last_attempt_at = statement_timestamp() + interval '1 hour',
            last_success_at = NULL,
            error_code = 'newer_failure', counts = '{"updated": 2}'::jsonb
        WHERE plugin_id = 'school' AND user_id = :user_id
    """),
        {"user_id": user.id},
    )
    await service.record_run(db_session, user.id, success=True, counts={"created": 99})
    state = await service.get_run_state(db_session, user.id)
    assert state is not None
    assert state.error_code == "newer_failure" and state.counts == {"updated": 2}
    assert state.last_success_at is not None and state.last_success_at < state.last_attempt_at

    success_time = state.last_success_at
    last_attempt = state.last_attempt_at
    await service.record_run(db_session, user.id, success=False, error_code="older_failure")
    state = await service.get_run_state(db_session, user.id)
    assert state is not None
    assert state.last_success_at == success_time and state.last_attempt_at == last_attempt
    assert state.error_code == "newer_failure" and state.counts == {"updated": 2}
