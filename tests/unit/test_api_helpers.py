"""REST 会话、CSRF、游标、资源引用解析。"""

from __future__ import annotations

import pytest
from starlette.requests import Request
from starlette.responses import Response

from meridian.api.csrf import assert_csrf, new_csrf_token, request_csrf_ok
from meridian.api.ids import parse_resource_ref
from meridian.api.pagination import clamp_limit, decode_cursor, encode_cursor
from meridian.api.session import dump_session, dump_widget_cookie, load_session, load_widget_cookie
from meridian.core.errors import InvalidPayloadError, PermissionDeniedError

pytestmark = pytest.mark.unit

SECRET = "0" * 64


def test_session_roundtrip() -> None:
    token = dump_session(SECRET, 42)
    assert load_session(SECRET, token, max_age=3600) == (42, 0)
    token = dump_session(SECRET, 42, session_epoch=3)
    assert load_session(SECRET, token, max_age=3600) == (42, 3)


def test_session_rejects_tampering() -> None:
    token = dump_session(SECRET, 42)
    assert load_session("1" * 64, token, max_age=3600) is None
    assert load_session(SECRET, token + "x", max_age=3600) is None


def test_widget_cookie_roundtrip_uses_distinct_salt() -> None:
    token = dump_widget_cookie(SECRET, user_id=7, token_id=9)
    assert load_widget_cookie(SECRET, token, max_age=3600) == (7, 9)
    session_token = dump_session(SECRET, 7)
    assert load_widget_cookie(SECRET, session_token, max_age=3600) is None
    assert load_session(SECRET, token, max_age=3600) is None


def test_cursor_roundtrip() -> None:
    token = encode_cursor({"id": 9, "start": "a"})
    assert decode_cursor(token) == {"id": 9, "start": "a"}
    assert decode_cursor(None) is None


def test_cursor_rejects_garbage() -> None:
    with pytest.raises(InvalidPayloadError):
        decode_cursor("%%%")


def test_clamp_limit() -> None:
    assert clamp_limit(None) == 50
    assert clamp_limit(10) == 10
    assert clamp_limit(9999) == 200
    with pytest.raises(InvalidPayloadError):
        clamp_limit(0)


def test_parse_resource_ref() -> None:
    assert parse_resource_ref("12") == ("id", 12)
    assert parse_resource_ref("uid:abc-1") == ("uid", "abc-1")
    with pytest.raises(InvalidPayloadError):
        parse_resource_ref("uid:")
    with pytest.raises(InvalidPayloadError):
        parse_resource_ref("nope")


def _request(method: str, *, cookie: str | None = None, header: str | None = None) -> Request:
    headers: list[tuple[bytes, bytes]] = []
    if cookie is not None:
        headers.append((b"cookie", f"meridian_csrf={cookie}".encode()))
    if header is not None:
        headers.append((b"x-csrf-token", header.encode()))
    return Request(
        {
            "type": "http",
            "method": method,
            "path": "/api/v1/x",
            "headers": headers,
        }
    )


def test_csrf_double_submit() -> None:
    token = new_csrf_token()
    assert request_csrf_ok(_request("POST", cookie=token, header=token))
    assert not request_csrf_ok(_request("POST", cookie=token, header="other"))
    assert_csrf(_request("GET"))
    with pytest.raises(PermissionDeniedError):
        assert_csrf(_request("POST", cookie=token, header="nope"))


def test_cookie_helpers_set_flags() -> None:
    from meridian.api.session import set_csrf_cookie, set_session_cookie, set_widget_cookie

    request = Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/",
            "headers": [],
            "scheme": "https",
        }
    )
    response = Response()
    set_session_cookie(response, request, "sess", max_age=60, require_https=False)
    set_csrf_cookie(response, request, "csrf", max_age=60, require_https=False)
    set_widget_cookie(response, request, "wdg", max_age=60, require_https=False)
    headers = {
        k.decode(): v.decode() for k, v in response.raw_headers if k.lower() == b"set-cookie"
    }
    combined = " ".join(response.headers.getlist("set-cookie"))
    assert "HttpOnly" in combined
    assert "meridian_csrf=" in combined
    assert "meridian_widget=" in combined
    assert "Path=/" in combined
    del headers
