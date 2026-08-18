"""集成测试标记与 REST 共用 fixture。数据库引擎 fixture 在 tests/conftest.py。"""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from meridian.core.config import Settings
from meridian.core.rate_limit import reset_limiter
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.users.service import UserService
from meridian.main import create_app
from tests.conftest import TEST_USER_TZID

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _reset_auth_limiter() -> Iterator[None]:
    reset_limiter()
    yield
    reset_limiter()


@pytest.fixture
def api_app(integration_settings: Settings, migrated_database: None) -> FastAPI:
    del migrated_database
    return create_app(integration_settings)


@pytest.fixture
def api_client(api_app: FastAPI) -> Iterator[TestClient]:
    with TestClient(api_app) as client:
        yield client


@pytest.fixture
async def api_account(
    integration_settings: Settings, migrated_database: None
) -> tuple[str, str]:
    del migrated_database
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    username = f"api-{uuid.uuid4().hex[:12]}"
    password = "login-pw"
    try:
        async with session_scope(factory) as session:
            await UserService().create_user(
                session,
                username=username,
                password=password,
                tzid=TEST_USER_TZID,
                runtime=RuntimeSettings.defaults(),
            )
        return username, password
    finally:
        await engine.dispose()


def csrf_headers(client: TestClient) -> dict[str, str]:
    token = client.cookies.get("meridian_csrf")
    assert token
    return {"X-CSRF-Token": token}


def login(client: TestClient, account: tuple[str, str]) -> dict[str, str]:
    username, password = account
    response = client.post(
        "/api/v1/auth/login", json={"username": username, "password": password}
    )
    assert response.status_code == 200, response.text
    return csrf_headers(client)
