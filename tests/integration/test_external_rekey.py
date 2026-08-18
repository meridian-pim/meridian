"""CLI：``meridian external rekey`` 轮换外部源凭证。"""

from __future__ import annotations

import asyncio
import contextlib
import io
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime

import pytest
from sqlalchemy import delete, update
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.cli import main
from meridian.core.config import Settings
from meridian.core.errors import InvalidPayloadError
from meridian.db.models.external import ExternalCollection, ExternalSource
from meridian.db.models.resource import DavResource
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.db.types import ExternalKind
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.users.service import UserService
from meridian.sync.credentials import decrypt_secret, encrypt_secret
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


def test_external_rekey_skips_undecryptable_rows(
    integration_settings: Settings, migrated_database: None
) -> None:
    del migrated_database

    async def _setup() -> int:
        await _purge_external(integration_settings)
        async with _session(integration_settings) as session:
            good = await _create_source(session, app_secret=_OLD_SECRET, password=_CALDAV_PASSWORD)
            await _create_source(
                session,
                app_secret=_OLD_SECRET,
                password=_CALDAV_PASSWORD,
                raw_blob=b"\x01" + b"\x00" * 28,
            )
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
        assert "rekeyed=1" in out
        assert "failed=1" in out
        assert _CALDAV_PASSWORD not in out
        assert _CALDAV_PASSWORD not in err
        blob = asyncio.run(_load(good_id))
        assert decrypt_secret(blob, app_secret=integration_settings.app_secret) == _CALDAV_PASSWORD
    finally:
        asyncio.run(_purge_external(integration_settings))
