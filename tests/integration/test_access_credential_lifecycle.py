"""四类访问凭据的期限与账号停用生命周期。"""

from __future__ import annotations

import hashlib
import uuid
from datetime import timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import FrozenClock, reset_clock, set_clock
from meridian.db.models.mcp_token import McpToken
from meridian.db.models.plugin_api_token import PluginApiToken
from meridian.db.models.user import DavCredential, User
from meridian.db.models.widget_token import WidgetToken
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.mcp_tokens.service import McpTokenService, reset_mcp_token_cache
from meridian.domain.users.service import UserService
from meridian.domain.widget_tokens.service import WidgetTokenService, reset_widget_token_cache
from tests.conftest import TEST_USER_TZID

pytestmark = pytest.mark.integration


async def test_dav_password_is_permanent_by_default_and_accepts_custom_expiry(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    frozen_clock: FrozenClock,
) -> None:
    previous = set_clock(frozen_clock)
    try:
        username = f"credential-{uuid.uuid4().hex[:12]}"
        user = await UserService().create_user(
            db_session,
            username=username,
            password="test-password",
            tzid=TEST_USER_TZID,
            runtime=runtime_settings,
        )
        service = UserService()
        permanent = await service.create_dav_password_for_user(
            db_session, user_id=user.id, label="default"
        )
        custom = await service.create_dav_password_for_user(
            db_session,
            user_id=user.id,
            label="custom",
            expires_at=frozen_clock.now() + timedelta(days=4),
        )
        assert permanent.expires_at is None
        assert custom.expires_at == frozen_clock.now() + timedelta(days=4)
        assert (
            await service.authenticate_dav(
                db_session, username=username, password=permanent.password
            )
            is not None
        )
        frozen_clock.advance(timedelta(days=5))
        assert (
            await service.authenticate_dav(db_session, username=username, password=custom.password)
            is None
        )
    finally:
        set_clock(previous)
        reset_clock()


async def test_account_deactivation_revokes_every_access_credential(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    frozen_clock: FrozenClock,
) -> None:
    reset_mcp_token_cache()
    reset_widget_token_cache()
    previous = set_clock(frozen_clock)
    try:
        username = f"credential-{uuid.uuid4().hex[:12]}"
        users = UserService()
        user = await users.create_user(
            db_session,
            username=username,
            password="test-password",
            tzid=TEST_USER_TZID,
            runtime=runtime_settings,
        )
        dav = await users.create_dav_password_for_user(db_session, user_id=user.id, label="dav")
        mcp = await McpTokenService().issue_for_user(db_session, user_id=user.id, label="mcp")
        widget = await WidgetTokenService().issue_for_user(
            db_session, user_id=user.id, label="widget"
        )
        plugin = PluginApiToken(
            user_id=user.id,
            label="plugin",
            token_hash=hashlib.sha256(b"opaque-secret").hexdigest(),
            scopes=[],
        )
        db_session.add(plugin)
        await db_session.flush()

        assert await McpTokenService().verify(db_session, mcp.token) is not None
        assert await WidgetTokenService().verify(db_session, widget.token) is not None
        await users.admin_update(db_session, user, actor_id=user.id + 1, is_active=False)

        assert (await db_session.get(DavCredential, dav.id)) is not None
        dav_row = await db_session.get(DavCredential, dav.id)
        mcp_row = await db_session.get(McpToken, mcp.token_id)
        widget_row = await db_session.get(WidgetToken, widget.token_id)
        plugin_row = await db_session.get(PluginApiToken, plugin.id)
        assert dav_row is not None
        assert mcp_row is not None
        assert widget_row is not None
        assert plugin_row is not None
        await db_session.refresh(dav_row)
        await db_session.refresh(mcp_row)
        await db_session.refresh(widget_row)
        await db_session.refresh(plugin_row)
        assert dav_row.revoked_at == frozen_clock.now()
        assert mcp_row.revoked_at == frozen_clock.now()
        assert widget_row.revoked_at == frozen_clock.now()
        assert plugin_row.revoked_at == frozen_clock.now()
        assert await McpTokenService().verify(db_session, mcp.token) is None
        assert await WidgetTokenService().verify(db_session, widget.token) is None

        await users.admin_update(db_session, user, actor_id=user.id + 1, is_active=True)
        reenabled_mcp = await db_session.get(McpToken, mcp.token_id)
        reenabled_widget = await db_session.get(WidgetToken, widget.token_id)
        assert reenabled_mcp is not None and reenabled_mcp.revoked_at is not None
        assert reenabled_widget is not None and reenabled_widget.revoked_at is not None
    finally:
        set_clock(previous)
        reset_clock()
        reset_mcp_token_cache()
        reset_widget_token_cache()


async def test_deactivation_rollback_does_not_leave_partial_revocation(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
) -> None:
    username = f"credential-{uuid.uuid4().hex[:12]}"
    users = UserService()
    user = await users.create_user(
        db_session,
        username=username,
        password="test-password",
        tzid=TEST_USER_TZID,
        runtime=runtime_settings,
    )
    dav = await users.create_dav_password_for_user(db_session, user_id=user.id, label="dav")
    mcp = await McpTokenService().issue_for_user(db_session, user_id=user.id, label="mcp")
    widget = await WidgetTokenService().issue_for_user(
        db_session, user_id=user.id, label="widget"
    )
    plugin = PluginApiToken(
        user_id=user.id,
        label="plugin",
        token_hash=hashlib.sha256(b"opaque-secret").hexdigest(),
        scopes=[],
    )
    db_session.add(plugin)
    await db_session.flush()
    user_id = user.id
    dav_id = dav.id
    mcp_id = mcp.token_id
    widget_id = widget.token_id
    plugin_id = plugin.id
    await db_session.commit()

    await users.admin_update(db_session, user, actor_id=user_id + 1, is_active=False)
    await db_session.rollback()

    persisted_user = await db_session.get(User, user_id)
    persisted_dav = await db_session.get(DavCredential, dav_id)
    persisted_mcp = await db_session.get(McpToken, mcp_id)
    persisted_widget = await db_session.get(WidgetToken, widget_id)
    persisted_plugin = await db_session.get(PluginApiToken, plugin_id)
    assert persisted_user is not None and persisted_user.is_active
    assert persisted_dav is not None and persisted_dav.revoked_at is None
    assert persisted_mcp is not None and persisted_mcp.revoked_at is None
    assert persisted_widget is not None and persisted_widget.revoked_at is None
    assert persisted_plugin is not None and persisted_plugin.revoked_at is None
