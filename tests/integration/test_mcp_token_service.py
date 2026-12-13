"""MCP token 领域服务：签发、校验、吊销、缓存。"""

from __future__ import annotations

import secrets
import uuid
from collections.abc import Iterator
from datetime import timedelta

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import FrozenClock, get_clock, reset_clock, set_clock
from meridian.core.errors import NotFoundError
from meridian.db.models.mcp_token import McpToken
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.mcp_tokens.schemas import format_mcp_token
from meridian.domain.mcp_tokens.service import McpTokenService, reset_mcp_token_cache
from meridian.domain.users.service import UserService
from tests.conftest import TEST_USER_TZID

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _reset_token_cache() -> Iterator[None]:
    reset_mcp_token_cache()
    yield
    reset_mcp_token_cache()


async def _create_user(session: AsyncSession, runtime: RuntimeSettings) -> str:
    username = f"mcp-{uuid.uuid4().hex[:12]}"
    await UserService().create_user(
        session,
        username=username,
        password="pw",
        tzid=TEST_USER_TZID,
        runtime=runtime,
    )
    return username


async def test_issue_then_verify(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    username = await _create_user(db_session, runtime_settings)
    service = McpTokenService()
    issued = await service.issue(db_session, username=username, label="hermes")
    assert issued.label == "hermes"
    assert issued.token.startswith("mrd_")
    user = await UserService().get_by_username(db_session, username)
    verified = await service.verify(db_session, issued.token)
    assert verified is not None
    assert verified.token_id == issued.token_id
    assert verified.user_id == user.id
    assert verified.label == "hermes"
    assert issued.show_original is False
    assert verified.show_original is False
    assert issued.expires_at is not None
    assert issued.expires_at == issued.created_at + timedelta(days=90)


async def test_expiration_can_be_custom_or_permanent(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    frozen_clock: FrozenClock,
) -> None:
    previous = set_clock(frozen_clock)
    try:
        username = await _create_user(db_session, runtime_settings)
        service = McpTokenService()
        custom = await service.issue(
            db_session,
            username=username,
            label="custom",
            expires_at=frozen_clock.now() + timedelta(days=7),
        )
        permanent = await service.issue(
            db_session, username=username, label="permanent", expires_at=None
        )
        assert custom.expires_at == frozen_clock.now() + timedelta(days=7)
        assert permanent.expires_at is None
        frozen_clock.advance(timedelta(days=8))
        assert await service.verify(db_session, custom.token) is None
        assert await service.verify(db_session, permanent.token) is not None
    finally:
        set_clock(previous)
        reset_clock()


async def test_verify_rejects_wrong_secret_truncated_and_unknown_id(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    username = await _create_user(db_session, runtime_settings)
    service = McpTokenService()
    issued = await service.issue(db_session, username=username, label="hermes")
    _prefix, id_b32, _secret = issued.token.split("_", 2)
    wrong = f"mrd_{id_b32}_{secrets.token_urlsafe(32)}"
    unknown = format_mcp_token(2**40, secrets.token_urlsafe(32))
    assert await service.verify(db_session, wrong) is None
    assert await service.verify(db_session, issued.token[:-4]) is None
    assert await service.verify(db_session, unknown) is None


async def test_revoke_then_verify_returns_none(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    username = await _create_user(db_session, runtime_settings)
    service = McpTokenService()
    issued = await service.issue(db_session, username=username, label="hermes")
    assert await service.verify(db_session, issued.token) is not None
    await service.revoke(db_session, username=username, token_id=issued.token_id)
    assert await service.verify(db_session, issued.token) is None
    with pytest.raises(NotFoundError):
        await service.revoke(db_session, username=username, token_id=issued.token_id)


async def test_last_used_at_and_list_includes_revoked(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    frozen_clock: FrozenClock,
) -> None:
    previous = set_clock(frozen_clock)
    try:
        username = await _create_user(db_session, runtime_settings)
        service = McpTokenService()
        issued = await service.issue(db_session, username=username, label="hermes")
        listed = await service.list_for_user(db_session, username=username)
        assert len(listed) == 1
        assert listed[0].last_used_at is None
        assert listed[0].revoked_at is None

        verified = await service.verify(db_session, issued.token)
        assert verified is not None
        listed = await service.list_for_user(db_session, username=username)
        assert listed[0].last_used_at == frozen_clock.now()

        await service.revoke(db_session, username=username, token_id=issued.token_id)
        listed = await service.list_for_user(db_session, username=username)
        assert len(listed) == 1
        assert listed[0].revoked_at == frozen_clock.now()
        assert listed[0].token_id == issued.token_id
    finally:
        set_clock(previous)
        reset_clock()


async def test_verify_cache_skips_touch_within_ttl(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    frozen_clock: FrozenClock,
) -> None:
    previous = set_clock(frozen_clock)
    try:
        username = await _create_user(db_session, runtime_settings)
        service = McpTokenService()
        issued = await service.issue(db_session, username=username, label="hermes")
        first = await service.verify(db_session, issued.token)
        assert first is not None
        used_at = (await service.list_for_user(db_session, username=username))[0].last_used_at
        assert used_at == frozen_clock.now()

        frozen_clock.advance(timedelta(seconds=30))
        second = await service.verify(db_session, issued.token)
        assert second is not None
        later = (await service.list_for_user(db_session, username=username))[0].last_used_at
        assert later == used_at
    finally:
        set_clock(previous)
        reset_clock()


async def test_cached_token_checks_database_revocation_from_another_process(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    username = await _create_user(db_session, runtime_settings)
    service = McpTokenService()
    issued = await service.issue(db_session, username=username, label="cached")
    assert await service.verify(db_session, issued.token) is not None
    await db_session.execute(
        update(McpToken).where(McpToken.id == issued.token_id).values(revoked_at=get_clock().now())
    )
    await db_session.flush()
    assert await service.verify(db_session, issued.token) is None


async def test_verify_inactive_user_returns_none(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    username = await _create_user(db_session, runtime_settings)
    service = McpTokenService()
    issued = await service.issue(db_session, username=username, label="hermes")
    user = await UserService().get_by_username(db_session, username)
    user.is_active = False
    await db_session.flush()
    assert await service.verify(db_session, issued.token) is None


async def test_update_show_original_invalidates_verify_cache(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    username = await _create_user(db_session, runtime_settings)
    service = McpTokenService()
    issued = await service.issue(db_session, username=username, label="hermes")
    first = await service.verify(db_session, issued.token)
    assert first is not None
    assert first.show_original is False
    await service.update_show_original(db_session, issued.token_id, show_original=True)
    second = await service.verify(db_session, issued.token)
    assert second is not None
    assert second.show_original is True
    listed = await service.list_for_user(db_session, username=username)
    assert listed[0].show_original is True
