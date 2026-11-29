"""Widget token 领域服务：签发、校验、吊销、CIDR、缓存。"""

from __future__ import annotations

import secrets
import uuid
from collections.abc import Iterator
from datetime import timedelta

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import FrozenClock, get_clock, reset_clock, set_clock
from meridian.core.errors import InvalidPayloadError, NotFoundError
from meridian.db.models.widget_token import WidgetToken
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.users.service import UserService
from meridian.domain.widget_tokens.schemas import client_ip_allowed, format_widget_token
from meridian.domain.widget_tokens.service import WidgetTokenService, reset_widget_token_cache
from tests.conftest import TEST_USER_TZID

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _reset_token_cache() -> Iterator[None]:
    reset_widget_token_cache()
    yield
    reset_widget_token_cache()


async def _create_user(session: AsyncSession, runtime: RuntimeSettings) -> str:
    username = f"wdg-{uuid.uuid4().hex[:12]}"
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
    service = WidgetTokenService()
    issued = await service.issue(db_session, username=username, label="kiosk")
    assert issued.label == "kiosk"
    assert issued.token.startswith("wdg_")
    user = await UserService().get_by_username(db_session, username)
    verified = await service.verify(db_session, issued.token)
    assert verified is not None
    assert verified.token_id == issued.token_id
    assert verified.user_id == user.id
    assert verified.label == "kiosk"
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
        service = WidgetTokenService()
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


async def test_verify_rejects_wrong_secret_and_mcp_prefix(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    username = await _create_user(db_session, runtime_settings)
    service = WidgetTokenService()
    issued = await service.issue(db_session, username=username, label="kiosk")
    _prefix, id_b32, _secret = issued.token.split("_", 2)
    wrong = f"wdg_{id_b32}_{secrets.token_urlsafe(32)}"
    unknown = format_widget_token(2**40, secrets.token_urlsafe(32))
    mcp_shaped = f"mrd_{id_b32}_{_secret}"
    assert await service.verify(db_session, wrong) is None
    assert await service.verify(db_session, issued.token[:-4]) is None
    assert await service.verify(db_session, unknown) is None
    assert await service.verify(db_session, mcp_shaped) is None


async def test_cidr_allow_and_deny(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    username = await _create_user(db_session, runtime_settings)
    service = WidgetTokenService()
    issued = await service.issue(
        db_session,
        username=username,
        label="office",
        allowed_cidrs="10.0.0.0/8,2001:db8::/32",
    )
    assert issued.allowed_cidrs
    assert await service.verify(db_session, issued.token, client_ip="10.1.2.3") is not None
    assert await service.verify(db_session, issued.token, client_ip="11.0.0.1") is None
    assert await service.verify(db_session, issued.token, client_ip=None) is None
    with pytest.raises(InvalidPayloadError):
        await service.issue(db_session, username=username, label="bad", allowed_cidrs="not-a-cidr")


def test_client_ip_allowed_empty_means_any() -> None:
    assert client_ip_allowed("", None) is True
    assert client_ip_allowed("", "127.0.0.1") is True
    assert client_ip_allowed("127.0.0.1/32", "127.0.0.1") is True
    assert client_ip_allowed("127.0.0.1/32", "10.0.0.1") is False


async def test_revoke_then_verify_returns_none(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    username = await _create_user(db_session, runtime_settings)
    service = WidgetTokenService()
    issued = await service.issue(db_session, username=username, label="kiosk")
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
        service = WidgetTokenService()
        issued = await service.issue(db_session, username=username, label="kiosk")
        listed = await service.list_for_user(db_session, username=username)
        assert len(listed) == 1
        assert listed[0].last_used_at is None

        verified = await service.verify(db_session, issued.token)
        assert verified is not None
        listed = await service.list_for_user(db_session, username=username)
        assert listed[0].last_used_at == frozen_clock.now()

        await service.revoke(db_session, username=username, token_id=issued.token_id)
        listed = await service.list_for_user(db_session, username=username)
        assert listed[0].revoked_at == frozen_clock.now()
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
        service = WidgetTokenService()
        issued = await service.issue(db_session, username=username, label="kiosk")
        assert await service.verify(db_session, issued.token) is not None
        first_used = (await service.list_for_user(db_session, username=username))[0].last_used_at
        frozen_clock.advance(timedelta(seconds=10))
        assert await service.verify(db_session, issued.token) is not None
        again = (await service.list_for_user(db_session, username=username))[0].last_used_at
        assert again == first_used
    finally:
        set_clock(previous)
        reset_clock()


async def test_cached_token_checks_database_revocation_from_another_process(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    username = await _create_user(db_session, runtime_settings)
    service = WidgetTokenService()
    issued = await service.issue(db_session, username=username, label="cached")
    assert await service.verify(db_session, issued.token) is not None
    await db_session.execute(
        update(WidgetToken)
        .where(WidgetToken.id == issued.token_id)
        .values(revoked_at=get_clock().now())
    )
    await db_session.flush()
    assert await service.verify(db_session, issued.token) is None
