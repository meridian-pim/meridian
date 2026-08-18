"""双提交 CSRF：cookie 与 ``X-CSRF-Token`` 头必须一致。"""

from __future__ import annotations

import secrets

from starlette.requests import Request

from meridian.api.session import CSRF_COOKIE, CSRF_HEADER
from meridian.core.errors import PermissionDeniedError

_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def request_csrf_ok(request: Request) -> bool:
    cookie = request.cookies.get(CSRF_COOKIE)
    header = request.headers.get(CSRF_HEADER)
    if cookie is None or header is None:
        return False
    return secrets.compare_digest(cookie, header)


def assert_csrf(request: Request) -> None:
    if request.method in _SAFE_METHODS:
        return
    if not request_csrf_ok(request):
        raise PermissionDeniedError("CSRF 校验失败")
