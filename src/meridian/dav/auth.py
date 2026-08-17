"""HTTP Basic authentication against DAV application passwords.

L1 adapter: may use Starlette. Must not import SQLAlchemy or ``meridian.db``.
Credential lookup and password verification go through ``UserService``.
The caller owns the transaction; this module never commits.
"""

from __future__ import annotations

import base64
import binascii
from datetime import datetime, timedelta
from typing import Any

from starlette.requests import Request

from meridian.core.clock import get_clock
from meridian.core.errors import AuthenticationError, RateLimitedError
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.users.service import UserService


class AuthRateLimiter:
    """Process-local sliding windows for one uvicorn worker (asyncio).

    Keys are ``f"{username.lower()}|{ip}"``. Timestamps come from
    ``get_clock().now()`` (aware UTC) so tests can freeze time.
    """

    def __init__(
        self,
        *,
        max_per_minute: int,
        max_failures: int,
        lockout_seconds: int,
    ) -> None:
        self._max_per_minute = max_per_minute
        self._max_failures = max_failures
        self._lockout_seconds = lockout_seconds
        self._attempts: dict[str, list[datetime]] = {}
        self._failures: dict[str, list[datetime]] = {}
        self._locked_until: dict[str, datetime] = {}

    def check(self, key: str) -> None:
        now = get_clock().now()
        locked_until = self._locked_until.get(key)
        if locked_until is not None:
            if now < locked_until:
                raise RateLimitedError("请求过于频繁")
            del self._locked_until[key]
        attempts = _prune(self._attempts.get(key, []), now, timedelta(seconds=60))
        if len(attempts) >= self._max_per_minute:
            raise RateLimitedError("请求过于频繁")
        attempts.append(now)
        self._attempts[key] = attempts

    def record_failure(self, key: str) -> None:
        now = get_clock().now()
        window = timedelta(seconds=self._lockout_seconds)
        failures = _prune(self._failures.get(key, []), now, window)
        failures.append(now)
        self._failures[key] = failures
        if len(failures) >= self._max_failures:
            self._locked_until[key] = now + window

    def record_success(self, key: str) -> None:
        self._failures.pop(key, None)
        self._locked_until.pop(key, None)

    def reconfigure(self, *, max_per_minute: int, max_failures: int, lockout_seconds: int) -> None:
        """Update thresholds in place; does not clear attempt or lockout state."""
        self._max_per_minute = max_per_minute
        self._max_failures = max_failures
        self._lockout_seconds = lockout_seconds


_limiter: AuthRateLimiter | None = None


def get_limiter(runtime: RuntimeSettings) -> AuthRateLimiter:
    """Lazy process-wide singleton. Tests may call ``reset_limiter()``.

    Changing ``auth.rate_limit_per_minute`` (and the other auth thresholds)
    is picked up on the next request without ``--apply``. ``reset_limiter()``
    still clears lock state.
    """
    global _limiter
    max_per_minute = runtime.auth.rate_limit_per_minute
    max_failures = runtime.auth.login_max_attempts
    lockout_seconds = runtime.auth.login_lockout_seconds
    if _limiter is None:
        _limiter = AuthRateLimiter(
            max_per_minute=max_per_minute,
            max_failures=max_failures,
            lockout_seconds=lockout_seconds,
        )
    else:
        _limiter.reconfigure(
            max_per_minute=max_per_minute,
            max_failures=max_failures,
            lockout_seconds=lockout_seconds,
        )
    return _limiter


def reset_limiter() -> None:
    global _limiter
    _limiter = None


async def authenticate_request(request: Request, session: Any, runtime: RuntimeSettings) -> Any:
    """Parse ``Authorization: Basic`` and return the authenticated ``User``.

    *session* is an ``AsyncSession``; typed as ``Any`` so this L1 module does
    not import SQLAlchemy. Missing or malformed credentials raise
    ``AuthenticationError``. The caller owns the transaction.
    """
    username, password = _parse_basic(request)
    ip = request.client.host if request.client is not None else "unknown"
    user_agent = request.headers.get("user-agent")
    key = f"{username.lower()}|{ip}"
    limiter = get_limiter(runtime)
    limiter.check(key)
    users = UserService()
    authenticated = await users.authenticate_dav(session, username=username, password=password)
    if authenticated is None:
        limiter.record_failure(key)
        raise AuthenticationError("认证失败")
    user, credential = authenticated
    limiter.record_success(key)
    await users.touch_dav_credential(session, credential, user_agent=user_agent)
    return user


def _parse_basic(request: Request) -> tuple[str, str]:
    header = request.headers.get("authorization")
    if header is None:
        raise AuthenticationError("认证失败")
    scheme, separator, token = header.partition(" ")
    if separator == "" or scheme.lower() != "basic" or not token.strip():
        raise AuthenticationError("认证失败")
    try:
        raw = _decode_basic_token(token.strip())
    except (binascii.Error, ValueError) as exc:
        raise AuthenticationError("认证失败") from exc
    try:
        decoded = raw.decode("utf-8")
    except UnicodeDecodeError:
        decoded = raw.decode("latin-1")
    if ":" not in decoded:
        raise AuthenticationError("认证失败")
    username, password = decoded.split(":", 1)
    if username == "":
        raise AuthenticationError("认证失败")
    return username, password


def _decode_basic_token(token: str) -> bytes:
    padded = token + "=" * (-len(token) % 4)
    return base64.b64decode(padded, validate=True)


def _prune(stamps: list[datetime], now: datetime, window: timedelta) -> list[datetime]:
    cutoff = now - window
    return [stamp for stamp in stamps if stamp > cutoff]
