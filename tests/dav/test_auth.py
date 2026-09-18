"""DAV HTTP Basic auth, rate limiter, and error XML mapping."""

from __future__ import annotations

import base64
import uuid
from collections.abc import Iterator
from datetime import timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import Request
from tests.conftest import TEST_USER_TZID

from meridian.core.clock import FrozenClock, reset_clock, set_clock
from meridian.core.errors import (
    AuthenticationError,
    NotFoundError,
    RateLimitedError,
    UnsupportedComponentError,
)
from meridian.dav.auth import (
    AuthRateLimiter,
    authenticate_request,
    reset_limiter,
)
from meridian.dav.deps import dav_credential_id_of, dav_show_original_of
from meridian.dav.errors import (
    WWW_AUTHENTICATE,
    RequestBodyTooLarge,
    cannot_modify_protected_property,
    exception_to_response,
    supported_address_data,
    supported_calendar_data,
)
from meridian.dav.webdav.depth import InfiniteDepthNotAllowed
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.users.service import UserService

pytestmark = pytest.mark.dav


@pytest.fixture(autouse=True)
def _reset_auth_limiter() -> Iterator[None]:
    reset_limiter()
    yield
    reset_limiter()


async def _create_dav_user(session: AsyncSession, runtime: RuntimeSettings) -> tuple[str, str]:
    username = f"dav-{uuid.uuid4().hex[:12]}"
    users = UserService()
    await users.create_user(
        session, username=username, password="login-pw", tzid=TEST_USER_TZID, runtime=runtime
    )
    created = await users.create_dav_password(session, username=username, label="iphone")
    return username, created.password


def _basic_request(
    username: str,
    password: str,
    *,
    ip: str = "1.2.3.4",
    user_agent: str = "TestClient",
) -> Request:
    token = base64.b64encode(f"{username}:{password}".encode()).decode("ascii")

    async def receive() -> dict[str, object]:
        return {"type": "http.request", "body": b"", "more_body": False}

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/",
        "raw_path": b"/",
        "query_string": b"",
        "headers": [
            (b"authorization", f"Basic {token}".encode("ascii")),
            (b"user-agent", user_agent.encode("ascii")),
            (b"host", b"meridian.test"),
        ],
        "client": (ip, 123),
        "server": ("meridian.test", 80),
    }
    return Request(scope, receive)


async def test_authenticate_dav_success_wrong_password_and_revoked(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    frozen_clock: FrozenClock,
) -> None:
    username, password = await _create_dav_user(db_session, runtime_settings)
    users = UserService()

    matched = await users.authenticate_dav(db_session, username=username.upper(), password=password)
    assert matched is not None
    user, credential = matched
    assert user.username == username
    assert credential.last_used_at is None

    assert (await users.authenticate_dav(db_session, username=username, password="wrong")) is None

    credential.revoked_at = frozen_clock.now()
    await db_session.flush()
    assert (await users.authenticate_dav(db_session, username=username, password=password)) is None


async def test_authenticate_dav_rejects_inactive_user(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    username, password = await _create_dav_user(db_session, runtime_settings)
    users = UserService()
    user = await users.get_by_username_ci(db_session, username)
    user.is_active = False
    await db_session.flush()

    with pytest.raises(NotFoundError):
        await users.get_by_username_ci(db_session, username)
    assert (await users.authenticate_dav(db_session, username=username, password=password)) is None


async def test_touch_dav_credential_sets_last_used(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    frozen_clock: FrozenClock,
) -> None:
    username, password = await _create_dav_user(db_session, runtime_settings)
    users = UserService()
    matched = await users.authenticate_dav(db_session, username=username, password=password)
    assert matched is not None
    _user, credential = matched
    long_ua = "A" * 600

    await users.touch_dav_credential(db_session, credential, user_agent=long_ua, clock=frozen_clock)

    assert credential.last_used_at == frozen_clock.now()
    assert credential.last_user_agent == "A" * 512


async def test_authenticate_request_basic_success(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    username, password = await _create_dav_user(db_session, runtime_settings)
    request = _basic_request(username, password)
    user = await authenticate_request(request, db_session, runtime_settings)
    assert user.username == username

    matched = await UserService().authenticate_dav(db_session, username=username, password=password)
    assert matched is not None
    assert matched[1].last_used_at is not None
    assert matched[1].last_user_agent == "TestClient"
    assert dav_credential_id_of(request) == matched[1].id
    assert dav_show_original_of(request) is False


async def test_authenticate_request_binds_updated_show_original(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    username, password = await _create_dav_user(db_session, runtime_settings)
    users = UserService()
    matched = await users.authenticate_dav(db_session, username=username, password=password)
    assert matched is not None
    await users.update_dav_show_original(db_session, matched[1].id, show_original=True)
    request = _basic_request(username, password)
    await authenticate_request(request, db_session, runtime_settings)
    assert dav_credential_id_of(request) == matched[1].id
    assert dav_show_original_of(request) is True


async def test_authenticate_request_rejects_bad_password(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    username, _password = await _create_dav_user(db_session, runtime_settings)
    request = _basic_request(username, "not-the-dav-password")
    with pytest.raises(AuthenticationError):
        await authenticate_request(request, db_session, runtime_settings)


async def test_authenticate_request_rejects_missing_authorization(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    async def receive() -> dict[str, object]:
        return {"type": "http.request", "body": b"", "more_body": False}

    request = Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/",
            "headers": [],
            "query_string": b"",
        },
        receive,
    )
    with pytest.raises(AuthenticationError):
        await authenticate_request(request, db_session, runtime_settings)


def test_auth_rate_limiter_lockout(frozen_clock: FrozenClock) -> None:
    previous = set_clock(frozen_clock)
    try:
        limiter = AuthRateLimiter(max_per_minute=3, max_failures=3, lockout_seconds=60)
        key = "alice|1.2.3.4"
        limiter.record_failure(key)
        limiter.record_failure(key)
        limiter.record_failure(key)
        with pytest.raises(RateLimitedError):
            limiter.check(key)
        frozen_clock.advance(timedelta(seconds=61))
        limiter.check(key)
        limiter.record_success(key)
        limiter.check(key)
    finally:
        set_clock(previous)
        reset_clock()


def test_exception_to_response_authentication_error_www_authenticate() -> None:
    response = exception_to_response(AuthenticationError("认证失败"))
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == WWW_AUTHENTICATE
    assert response.body == b""


def test_exception_to_response_infinite_depth() -> None:
    response = exception_to_response(InfiniteDepthNotAllowed())
    assert response.status_code == 403
    assert b"propfind-finite-depth" in response.body
    content_type = response.headers["content-type"]
    assert "application/xml" in content_type
    assert "charset=utf-8" in content_type.lower()


def test_exception_to_response_request_body_too_large() -> None:
    response = exception_to_response(RequestBodyTooLarge(size=100, limit=32))
    assert response.status_code == 413
    assert response.body == b""


def test_cannot_modify_protected_property_and_supported_calendar_data() -> None:
    protected = cannot_modify_protected_property()
    assert protected.status_code == 403
    assert b"cannot-modify-protected-property" in protected.body

    calendar_data = supported_calendar_data()
    assert calendar_data.status_code == 403
    assert b"supported-calendar-data" in calendar_data.body

    address_data = supported_address_data()
    assert address_data.status_code == 403
    assert b"supported-address-data" in address_data.body

    calendar_component = exception_to_response(
        UnsupportedComponentError("nope", component_type="VJOURNAL")
    )
    assert calendar_component.status_code == 403
    assert b"supported-calendar-data" in calendar_component.body

    contact_component = exception_to_response(
        UnsupportedComponentError("nope", component_type="VEVENT", collection_type="addressbook")
    )
    assert contact_component.status_code == 403
    assert b"supported-address-data" in contact_component.body
