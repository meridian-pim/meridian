"""CLI：``meridian external rekey`` 轮换外部源凭证。"""

from __future__ import annotations

import asyncio
import contextlib
import io
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.cli import main
from meridian.core.config import Settings
from meridian.core.errors import InvalidPayloadError
from meridian.db.models.app_settings import AppSetting
from meridian.db.models.external import ExternalCollection, ExternalSource
from meridian.db.models.resource import DavResource
from meridian.db.models.user_plugin_setting import UserPluginSetting
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.db.types import ExternalKind
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.users.service import UserService
from meridian.plugins.loader import load_plugins, reset_loaded_plugins
from meridian.sync.credentials import (
    decrypt_plugin_setting,
    decrypt_secret,
    encrypt_plugin_setting,
    encrypt_secret,
)
from tests.conftest import TEST_USER_TZID

pytestmark = pytest.mark.integration

_OLD_SECRET = "1" * 64
_CALDAV_PASSWORD = "caldav-pw-must-not-appear"


@asynccontextmanager
async def _session(settings: Settings) -> AsyncIterator[AsyncSession]:
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    try:
        async with session_scope(factory) as session:
            yield session
    finally:
        await engine.dispose()


async def _purge_external(settings: Settings) -> None:
    async with _session(settings) as session:
        await session.execute(
            update(DavResource)
            .where(DavResource.external_source_id.is_not(None))
            .values(external_source_id=None)
        )
        await session.execute(delete(ExternalCollection))
        await session.execute(delete(ExternalSource))


async def _purge_plugin_settings(settings: Settings, plugin_id: str) -> None:
    async with _session(settings) as session:
        await session.execute(
            delete(AppSetting).where(AppSetting.key.like(f"plugin.{plugin_id}.%"))
        )
        await session.execute(
            delete(UserPluginSetting).where(UserPluginSetting.plugin_id == plugin_id)
        )


def _cli(argv: list[str]) -> str:
    stdout = io.StringIO()
    stderr = io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = main(argv)
    assert code == 0, stderr.getvalue() or stdout.getvalue()
    return stdout.getvalue()


def _cli_result(argv: list[str]) -> tuple[int, str, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        try:
            code = main(argv)
        except SystemExit as exc:
            raw = exc.code
            code = raw if isinstance(raw, int) else 1
    return code, stdout.getvalue(), stderr.getvalue()


async def _create_source(
    session: AsyncSession,
    *,
    app_secret: str,
    password: str,
    deleted: bool = False,
    raw_blob: bytes | None = None,
) -> ExternalSource:
    username = f"ext-{uuid.uuid4().hex[:12]}"
    user = await UserService().create_user(
        session,
        username=username,
        password="pw",
        tzid=TEST_USER_TZID,
        runtime=RuntimeSettings.defaults(),
    )
    blob = raw_blob if raw_blob is not None else encrypt_secret(password, app_secret=app_secret)
    source = ExternalSource(
        user_id=user.id,
        name="school",
        kind=ExternalKind.CALDAV,
        base_url="https://cal.example/dav/",
        username="dav-user",
        encrypted_credentials=blob,
        sync_interval_seconds=3600,
        enabled=True,
    )
    if deleted:
        source.deleted_at = datetime.now(UTC)
    session.add(source)
    await session.flush()
    return source


_ROTATION_PLUGIN = """\
from meridian.core.settings_registry import SettingDescriptor, SettingType
from meridian.plugins.context import PluginContext

PLUGIN_NAME = "Rotation probe"
PLUGIN_VERSION = "0.1.0"

def register(ctx: PluginContext) -> None:
    ctx.register_admin_setting(SettingDescriptor(
        key="mailbox", type=SettingType.STR, default="", description="邮箱凭据", secret=True
    ))
    ctx.register_user_setting(SettingDescriptor(
        key="private_value", type=SettingType.STR, default="", description="用户凭据", secret=True
    ))
"""


def test_external_rekey_round_trip(integration_settings: Settings, migrated_database: None) -> None:
    del migrated_database

    async def _setup() -> tuple[int, int]:
        await _purge_external(integration_settings)
        async with _session(integration_settings) as session:
            live = await _create_source(session, app_secret=_OLD_SECRET, password=_CALDAV_PASSWORD)
            gone = await _create_source(
                session,
                app_secret=_OLD_SECRET,
                password=_CALDAV_PASSWORD,
                deleted=True,
            )
            return int(live.id), int(gone.id)

    async def _load(source_id: int) -> bytes:
        async with _session(integration_settings) as session:
            source = await session.get(ExternalSource, source_id)
            assert source is not None
            blob = source.encrypted_credentials
            assert blob is not None
            return blob

    try:
        live_id, gone_id = asyncio.run(_setup())
        out = _cli(["external", "rekey", "--old-secret", _OLD_SECRET])
        assert "rekeyed=2" in out
        assert "failed=0" in out
        assert _CALDAV_PASSWORD not in out
        new_secret = integration_settings.app_secret
        for source_id in (live_id, gone_id):
            blob = asyncio.run(_load(source_id))
            assert decrypt_secret(blob, app_secret=new_secret) == _CALDAV_PASSWORD
            with pytest.raises(InvalidPayloadError):
                decrypt_secret(blob, app_secret=_OLD_SECRET)
    finally:
        asyncio.run(_purge_external(integration_settings))


def test_external_rekey_preflight_failure_leaves_every_row_unchanged(
    integration_settings: Settings, migrated_database: None
) -> None:
    del migrated_database

    async def _setup() -> int:
        await _purge_external(integration_settings)
        await _purge_plugin_settings(integration_settings, "atomicprobe")
        async with _session(integration_settings) as session:
            good = await _create_source(session, app_secret=_OLD_SECRET, password=_CALDAV_PASSWORD)
            await _create_source(
                session,
                app_secret=_OLD_SECRET,
                password=_CALDAV_PASSWORD,
                raw_blob=b"\x01" + b"\x00" * 28,
            )
            session.add(AppSetting(key="plugin.atomicprobe.secret", value="enc:v1:bad"))
            return int(good.id)

    async def _load(source_id: int) -> bytes:
        async with _session(integration_settings) as session:
            source = await session.get(ExternalSource, source_id)
            assert source is not None
            blob = source.encrypted_credentials
            assert blob is not None
            return blob

    try:
        good_id = asyncio.run(_setup())
        code, out, err = _cli_result(["external", "rekey", "--old-secret", _OLD_SECRET])
        assert code == 1
        assert "rekeyed=0" in out
        assert "failed=2" in out
        assert _CALDAV_PASSWORD not in out
        assert _CALDAV_PASSWORD not in err
        blob = asyncio.run(_load(good_id))
        assert decrypt_secret(blob, app_secret=_OLD_SECRET) == _CALDAV_PASSWORD
        with pytest.raises(InvalidPayloadError):
            decrypt_secret(blob, app_secret=integration_settings.app_secret)
    finally:
        asyncio.run(_purge_external(integration_settings))
        asyncio.run(_purge_plugin_settings(integration_settings, "atomicprobe"))


def test_external_rekey_covers_ics_and_plugin_secrets(
    integration_settings: Settings,
    migrated_database: None,
    tmp_path: Path,
) -> None:
    del migrated_database
    plugin_id = "rotationprobe"
    plugins_dir = tmp_path / "plugins"
    empty_root = tmp_path / "empty"
    empty_root.mkdir()
    plugin_dir = plugins_dir / plugin_id
    plugin_dir.mkdir(parents=True)
    (plugin_dir / "__init__.py").write_text(_ROTATION_PLUGIN, encoding="utf-8")
    load_plugins(in_tree_root=empty_root, extra_dir=plugins_dir)

    async def _setup() -> tuple[int, int, bytes, str, str]:
        await _purge_external(integration_settings)
        await _purge_plugin_settings(integration_settings, plugin_id)
        async with _session(integration_settings) as session:
            user = await UserService().create_user(
                session,
                username=f"rotate-{uuid.uuid4().hex[:12]}",
                password="pw",
                tzid=TEST_USER_TZID,
                runtime=RuntimeSettings.defaults(),
            )
            source = ExternalSource(
                user_id=user.id,
                name="ics subscription",
                kind=ExternalKind.ICS,
                base_url="https://feed.example/calendar.ics",
                encrypted_url=encrypt_secret(
                    "https://feed.example/calendar.ics?key=hidden", app_secret=_OLD_SECRET
                ),
                sync_interval_seconds=3600,
                enabled=True,
            )
            session.add(source)
            assert source.encrypted_url is not None
            global_value = encrypt_plugin_setting("global-secret", app_secret=_OLD_SECRET)
            legacy_value = "legacy-user-secret"
            session.add_all(
                [
                    AppSetting(key=f"plugin.{plugin_id}.mailbox", value=global_value),
                    UserPluginSetting(
                        user_id=user.id,
                        plugin_id=plugin_id,
                        key="private_value",
                        value=legacy_value,
                    ),
                    AppSetting(key=f"plugin.{plugin_id}.ordinary", value="plain preference"),
                ]
            )
            await session.flush()
            return int(source.id), int(user.id), source.encrypted_url, global_value, legacy_value

    async def _read(source_id: int, user_id: int) -> tuple[bytes, str, str, object]:
        async with _session(integration_settings) as session:
            source = await session.get(ExternalSource, source_id)
            global_setting = await session.get(AppSetting, f"plugin.{plugin_id}.mailbox")
            user_setting = await session.scalar(
                select(UserPluginSetting).where(
                    UserPluginSetting.user_id == user_id,
                    UserPluginSetting.plugin_id == plugin_id,
                    UserPluginSetting.key == "private_value",
                )
            )
            ordinary = await session.get(AppSetting, f"plugin.{plugin_id}.ordinary")
            assert source is not None and source.encrypted_url is not None
            assert global_setting is not None and user_setting is not None and ordinary is not None
            assert isinstance(global_setting.value, str)
            assert isinstance(user_setting.value, str)
            return source.encrypted_url, global_setting.value, user_setting.value, ordinary.value

    try:
        source_id, user_id, old_url_blob, _old_global, _ = asyncio.run(_setup())
        out = _cli(["external", "rekey", "--old-secret", _OLD_SECRET])
        assert "rekeyed=1" in out and "failed=0" in out
        assert "plugin_global=1" in out and "plugin_user=1" in out
        new_url, new_global, new_user, ordinary = asyncio.run(_read(source_id, user_id))
        assert new_url != old_url_blob
        assert decrypt_secret(new_url, app_secret=integration_settings.app_secret).endswith(
            "key=hidden"
        )
        assert (
            decrypt_plugin_setting(new_global, app_secret=integration_settings.app_secret)
            == "global-secret"
        )
        assert (
            decrypt_plugin_setting(new_user, app_secret=integration_settings.app_secret)
            == "legacy-user-secret"
        )
        assert ordinary == "plain preference"
    finally:
        asyncio.run(_purge_external(integration_settings))
        asyncio.run(_purge_plugin_settings(integration_settings, plugin_id))
        reset_loaded_plugins()
