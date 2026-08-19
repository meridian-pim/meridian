"""登录限流审计：onset 合并、本进程锁定列表、非管理员 403。"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from meridian.core.config import Settings
from meridian.db.models.audit import AuditLog
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.users.service import UserService
from tests.conftest import TEST_USER_TZID
from tests.integration.conftest import login

pytestmark = pytest.mark.integration


@pytest.fixture
async def admin_account(integration_settings: Settings, migrated_database: None) -> tuple[str, str]:
    del migrated_database
    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    username = f"admin-{uuid.uuid4().hex[:12]}"
    password = "login-pw"
    try:
        async with session_scope(factory) as session:
            await UserService().create_user(
                session,
                username=username,
                password=password,
                tzid=TEST_USER_TZID,
                runtime=RuntimeSettings.defaults(),
                is_admin=True,
            )
        return username, password
    finally:
        await engine.dispose()


def _restore_setting(client: TestClient, headers: dict[str, str], key: str) -> None:
    response = client.patch(
        "/api/v1/admin/settings",
        json={"items": [{"key": key, "unset": True}]},
        headers=headers,
    )
    assert response.status_code == 200, response.text


async def test_throttle_audit_is_coalesced_and_locks_are_listed(
    api_client: TestClient,
    admin_account: tuple[str, str],
    api_account: tuple[str, str],
    integration_settings: Settings,
) -> None:
    victim, _password = api_account
    admin_headers = login(api_client, admin_account)
    patched = api_client.patch(
        "/api/v1/admin/settings",
        json={"items": [{"key": "auth.login_max_attempts", "value": 3}]},
        headers=admin_headers,
    )
    assert patched.status_code == 200, patched.text
    try:
        for _ in range(3):
            failed = api_client.post(
                "/api/v1/auth/login", json={"username": victim, "password": "nope"}
            )
            assert failed.status_code == 401, failed.text
        statuses: list[int] = []
        for _ in range(12):
            limited = api_client.post(
                "/api/v1/auth/login", json={"username": victim, "password": "nope"}
            )
            statuses.append(limited.status_code)
            if limited.status_code == 429:
                assert limited.json()["error"]["code"] == "rate_limited"
                assert "onset_identity" not in limited.json()["error"]["detail"]
        assert 429 in statuses

        engine = create_engine(integration_settings)
        factory = create_session_factory(engine)
        try:
            async with session_scope(factory) as session:
                rows = list(
                    (
                        await session.scalars(
                            select(AuditLog).where(AuditLog.action == "auth.rate_limited")
                        )
                    ).all()
                )
        finally:
            await engine.dispose()
        matching = [
            row
            for row in rows
            if str(row.detail.get("identity", "")).startswith(f"{victim.lower()}|")
        ]
        assert len(matching) == 1
        assert matching[0].detail.get("reason") == "lockout"

        locks = api_client.get("/api/v1/admin/rate-limit-locks", headers=admin_headers)
        assert locks.status_code == 200, locks.text
        identities = [item["identity"] for item in locks.json()["items"]]
        assert any(item.startswith(f"{victim.lower()}|") for item in identities)
        assert all("locked_until" in item for item in locks.json()["items"])
    finally:
        _restore_setting(api_client, admin_headers, "auth.login_max_attempts")


def test_rate_limit_locks_non_admin_is_403(
    api_client: TestClient, api_account: tuple[str, str]
) -> None:
    headers = login(api_client, api_account)
    response = api_client.get("/api/v1/admin/rate-limit-locks", headers=headers)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "permission_denied"
