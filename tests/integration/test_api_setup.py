"""首次向导：独立库，避免 meridian_test 里已有用户。"""

from __future__ import annotations

import asyncio
import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine.url import make_url

from meridian.core.config import Settings, get_settings
from meridian.db.models.audit import AuditLog
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.main import create_app
from tests.conftest import ensure_database, wipe_public_schema

pytestmark = pytest.mark.integration

_SETUP_DB = "meridian_setup_test"


def _setup_url() -> str:
    url = make_url(os.environ["DATABASE_URL"])
    return url.set(database=_SETUP_DB).render_as_string(hide_password=False)


def _engine_settings() -> Settings:
    return Settings(
        database_url=_setup_url(),
        app_secret="0" * 64,
        scheduler_enabled=False,
        db_preflight=False,
        log_format="console",
        log_level="WARNING",
    )


@pytest.fixture
def setup_client(integration_settings: Settings) -> Iterator[TestClient]:
    del integration_settings
    url = _setup_url()
    asyncio.run(ensure_database(url))
    asyncio.run(wipe_public_schema(url))
    previous = os.environ["DATABASE_URL"]
    os.environ["DATABASE_URL"] = url
    get_settings.cache_clear()
    settings = Settings(
        database_url=url,
        app_secret="0" * 64,
        auto_migrate=False,
        scheduler_enabled=False,
        db_preflight=True,
        log_format="console",
        log_level="WARNING",
    )
    try:
        with TestClient(create_app(settings)) as client:
            yield client
    finally:
        os.environ["DATABASE_URL"] = previous
        get_settings.cache_clear()


def test_setup_status_empty_then_complete(setup_client: TestClient) -> None:
    status = setup_client.get("/api/v1/setup")
    assert status.status_code == 200, status.text
    body = status.json()
    assert body["needs_setup"] is True
    assert body["defaults"]["tzid"]
    assert body["defaults"]["week_start"] == 1
    assert body["defaults"]["base_url"]

    created = setup_client.post(
        "/api/v1/setup",
        json={
            "username": "owner",
            "password": "owner-pass",
            "display_name": "Owner",
            "tzid": "Asia/Shanghai",
            "week_start": 7,
            "base_url": "https://pim.example",
        },
    )
    assert created.status_code == 200, created.text
    payload = created.json()
    assert payload["user"]["username"] == "owner"
    assert payload["user"]["is_admin"] is True
    assert payload["user"]["default_tzid"] == "Asia/Shanghai"
    assert payload["user"]["week_start"] == 7
    assert payload["csrf_token"]
    assert setup_client.cookies.get("meridian_session")

    me = setup_client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["username"] == "owner"

    again = setup_client.get("/api/v1/setup")
    assert again.status_code == 200
    assert again.json()["needs_setup"] is False

    second = setup_client.post(
        "/api/v1/setup",
        json={"username": "other", "password": "other-pass"},
    )
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "setup_already_complete"


def test_setup_writes_audit(setup_client: TestClient) -> None:
    created = setup_client.post(
        "/api/v1/setup",
        json={"username": "auditor", "password": "audit-pass"},
    )
    assert created.status_code == 200, created.text

    async def _assert_audit() -> None:
        engine = create_engine(_engine_settings())
        factory = create_session_factory(engine)
        try:
            async with session_scope(factory) as session:
                rows = (
                    await session.scalars(
                        select(AuditLog).where(AuditLog.action == "setup.completed")
                    )
                ).all()
                assert len(rows) == 1
                assert rows[0].detail.get("username") == "auditor"
        finally:
            await engine.dispose()

    asyncio.run(_assert_audit())
