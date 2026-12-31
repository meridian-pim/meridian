"""签名会话 cookie。

REST 用 itsdangerous 签发 ``meridian_session``（HttpOnly / SameSite=Lax）。
``meridian_widget`` 用不同 salt，只给 ``/api/v1/widget/*`` 只读嵌入用。
与 DAV Basic、MCP Bearer 互不复用。
"""

from __future__ import annotations

from typing import Any

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from starlette.requests import Request
from starlette.responses import Response

SESSION_COOKIE = "meridian_session"
WIDGET_COOKIE = "meridian_widget"
CSRF_COOKIE = "meridian_csrf"
CSRF_HEADER = "X-CSRF-Token"
_SALT = "meridian-session"
_WIDGET_SALT = "meridian-widget"


def _serializer(secret: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(secret, salt=_SALT)


def _widget_serializer(secret: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(secret, salt=_WIDGET_SALT)


def dump_session(secret: str, user_id: int, *, session_epoch: int = 0) -> str:
    return _serializer(secret).dumps({"uid": user_id, "sv": session_epoch})


def load_session(secret: str, token: str, *, max_age: int) -> tuple[int, int] | None:
    try:
        payload: Any = _serializer(secret).loads(token, max_age=max_age)
    except (BadSignature, SignatureExpired, TypeError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    user_id = payload.get("uid")
    if not isinstance(user_id, int) or user_id <= 0:
        return None
    epoch = payload.get("sv", 0)
    if not isinstance(epoch, int) or isinstance(epoch, bool) or epoch < 0:
        return None
    return user_id, epoch


def cookie_secure(request: Request, *, require_https: bool) -> bool:
    return require_https or request.url.scheme == "https"


def set_session_cookie(
    response: Response,
    request: Request,
    token: str,
    *,
    max_age: int,
    require_https: bool,
) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=max_age,
        httponly=True,
        secure=cookie_secure(request, require_https=require_https),
        samesite="lax",
        path="/",
    )


def set_csrf_cookie(
    response: Response,
    request: Request,
    token: str,
    *,
    max_age: int,
    require_https: bool,
) -> None:
    response.set_cookie(
        CSRF_COOKIE,
        token,
        max_age=max_age,
        httponly=False,
        secure=cookie_secure(request, require_https=require_https),
        samesite="lax",
        path="/",
    )


def dump_widget_cookie(secret: str, *, user_id: int, token_id: int, key_version: int = 1) -> str:
    return _widget_serializer(secret).dumps(
        {"uid": user_id, "tid": token_id, "version": key_version}
    )


def load_widget_cookie(secret: str, token: str, *, max_age: int) -> tuple[int, int, int] | None:
    try:
        payload: Any = _widget_serializer(secret).loads(token, max_age=max_age)
    except (BadSignature, SignatureExpired, TypeError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    user_id = payload.get("uid")
    token_id = payload.get("tid")
    if not isinstance(user_id, int) or isinstance(user_id, bool) or user_id <= 0:
        return None
    if not isinstance(token_id, int) or isinstance(token_id, bool) or token_id <= 0:
        return None
    version = payload.get("version", 1)
    if type(version) is not int or version < 1:
        return None
    return user_id, token_id, version


def set_widget_cookie(
    response: Response,
    request: Request,
    token: str,
    *,
    max_age: int,
    require_https: bool,
) -> None:
    response.set_cookie(
        WIDGET_COOKIE,
        token,
        max_age=max_age,
        httponly=True,
        secure=cookie_secure(request, require_https=require_https),
        samesite="lax",
        path="/",
    )


def clear_widget_cookie(
    response: Response,
    request: Request,
    *,
    require_https: bool,
) -> None:
    secure = cookie_secure(request, require_https=require_https)
    response.delete_cookie(WIDGET_COOKIE, path="/", secure=secure, httponly=True, samesite="lax")


def clear_auth_cookies(
    response: Response,
    request: Request,
    *,
    require_https: bool,
) -> None:
    secure = cookie_secure(request, require_https=require_https)
    response.delete_cookie(SESSION_COOKIE, path="/", secure=secure, httponly=True, samesite="lax")
    response.delete_cookie(CSRF_COOKIE, path="/", secure=secure, httponly=False, samesite="lax")
