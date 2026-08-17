"""DAV HTTP 测试共用 fixture。"""

from __future__ import annotations

import base64
import uuid
from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from tests.conftest import TEST_USER_TZID

from meridian.core.config import Settings
from meridian.dav.auth import reset_limiter
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.users.service import UserService
from meridian.main import create_app


@pytest.fixture(autouse=True)
def _reset_auth_limiter() -> Iterator[None]:
    reset_limiter()
    yield
    reset_limiter()


@pytest.fixture
def dav_app(integration_settings: Settings, migrated_database: None) -> FastAPI:
    del migrated_database
    return create_app(integration_settings)


@pytest.fixture
def dav_client(dav_app: FastAPI) -> Iterator[TestClient]:
    with TestClient(dav_app) as client:
        yield client


@pytest.fixture
async def dav_account(integration_settings: Settings, migrated_database: None) -> tuple[str, str]:
    del migrated_database
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    username = f"dav-{uuid.uuid4().hex[:12]}"
    try:
        async with session_scope(factory) as session:
            users = UserService()
            await users.create_user(
                session,
                username=username,
                password="login-pw",
                tzid=TEST_USER_TZID,
                runtime=RuntimeSettings.defaults(),
            )
            created = await users.create_dav_password(
                session, username=username, label="test-client"
            )
            return username, created.password
    finally:
        await engine.dispose()


@pytest.fixture
def dav_auth_header(dav_account: tuple[str, str]) -> dict[str, str]:
    username, password = dav_account
    token = base64.b64encode(f"{username}:{password}".encode()).decode("ascii")
    return {"Authorization": f"Basic {token}"}
