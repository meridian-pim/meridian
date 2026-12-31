"""双提交 CSRF：cookie 与 ``X-CSRF-Token`` 头必须一致。"""

from __future__ import annotations

import re
import secrets

from starlette.requests import Request

from meridian.api.session import CSRF_COOKIE, CSRF_HEADER
from meridian.core.errors import PermissionDeniedError

_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
_TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_-]{43}", re.ASCII)


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def valid_csrf_token(token: str | None) -> bool:
    """只接受服务端签发的 32 字节 URL-safe 令牌格式。"""
    return token is not None and _TOKEN_PATTERN.fullmatch(token) is not None


def request_csrf_ok(request: Request) -> bool:
    cookie = request.cookies.get(CSRF_COOKIE)
    header = request.headers.get(CSRF_HEADER)
    if cookie is None or header is None or not cookie.isascii() or not header.isascii():
        return False
    return secrets.compare_digest(cookie, header)


def assert_csrf(request: Request) -> None:
    if request.method in _SAFE_METHODS:
        return
    if not request_csrf_ok(request):
        # 只有进入业务处理前的这次拒绝，客户端才可刷新并重试一次。
        raise PermissionDeniedError("CSRF 校验失败", reason="csrf_mismatch")
