"""HTTP Basic authentication against DAV application passwords.

L1 adapter: may use Starlette. Must not import SQLAlchemy or ``meridian.db``.
Credential lookup and password verification go through ``UserService``.
The caller owns the transaction; this module never commits.
"""

from __future__ import annotations

import base64
import binascii
from typing import Any

from starlette.requests import Request

from meridian.core.errors import AuthenticationError
from meridian.core.rate_limit import AuthRateLimiter, reset_limiter
from meridian.core.rate_limit import get_limiter as get_shared_limiter
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.users.service import UserService

__all__ = [
    "AuthRateLimiter",
    "authenticate_request",
    "get_limiter",
    "reset_limiter",
]


def get_limiter(runtime: RuntimeSettings) -> AuthRateLimiter:
    """Process-wide singleton shared with REST. Tests may call ``reset_limiter()``.

    Changing ``auth.rate_limit_per_minute`` (and the other auth thresholds)
    is picked up on the next request without ``--apply``. ``reset_limiter()``
    still clears lock state.
    """
    return get_shared_limiter(
        max_per_minute=runtime.auth.rate_limit_per_minute,
        max_failures=runtime.auth.login_max_attempts,
        lockout_seconds=runtime.auth.login_lockout_seconds,
    )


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
    request.state.dav_credential_id = credential.id
    request.state.dav_show_original = bool(credential.show_original)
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
