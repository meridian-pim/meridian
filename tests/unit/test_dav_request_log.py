"""DAV 调试日志：关闭路径零缓冲、截断、凭证隔离、写失败不影响请求。"""

from __future__ import annotations

import base64
from dataclasses import replace
from typing import Any

import pytest
from fastapi import FastAPI
from starlette.requests import Request
from starlette.responses import Response

from meridian.dav.middleware import dav_logging_middleware
from meridian.db.models.dav_request_log import DavRequestLog
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.app_settings.service import prime_snapshot_cache
from meridian.domain.dav_debug.service import BODY_CAP_BYTES, TRUNCATION_MARKER, decode_capped

pytestmark = pytest.mark.unit

_CANARY = "DAV-PASSWORD-CANARY-xyz"


def test_decode_capped_keeps_short_body() -> None:
    assert decode_capped(b"<propfind/>") == "<propfind/>"
    assert TRUNCATION_MARKER not in decode_capped(b"x" * BODY_CAP_BYTES)


def test_decode_capped_appends_marker_past_64kib() -> None:
    raw = b"A" * (BODY_CAP_BYTES + 50)
    text = decode_capped(raw)
    assert text.endswith(TRUNCATION_MARKER)
    assert text[:BODY_CAP_BYTES] == "A" * BODY_CAP_BYTES
    assert len(text.encode()) == BODY_CAP_BYTES + len(TRUNCATION_MARKER.encode())


def _request(
    body: bytes,
    *,
    factory: object | None,
    headers: list[tuple[bytes, bytes]] | None = None,
    path: str = "/dav/",
) -> Request:
    sent = False

    async def receive() -> dict[str, object]:
        nonlocal sent
        if sent:
            return {"type": "http.request", "body": b"", "more_body": False}
        sent = True
        return {"type": "http.request", "body": body, "more_body": False}

    extra = headers or []
    extra.append((b"content-length", str(len(body)).encode("ascii")))
    request = Request(
        {
            "type": "http",
            "method": "PROPFIND",
            "path": path,
            "headers": extra,
            "query_string": b"",
        },
        receive,
    )
    app = FastAPI()
    app.state.session_factory = factory
    request.scope["app"] = app
    return request


class _FakeSession:
    def __init__(self) -> None:
        self.added: list[object] = []
        self.info: dict[str, Any] = {}

    def add(self, obj: object) -> None:
        self.added.append(obj)

    async def flush(self) -> None:
        return None

    async def commit(self) -> None:
        return None

    async def rollback(self) -> None:
        return None

    async def __aenter__(self) -> _FakeSession:
        return self

    async def __aexit__(self, *args: object) -> None:
        return None


class _Factory:
    def __init__(self, session: _FakeSession) -> None:
        self.session = session

    def __call__(self) -> _FakeSession:
        return self.session


def _prime(*, debug: bool) -> None:
    runtime = RuntimeSettings.defaults()
    prime_snapshot_cache(replace(runtime, dav=replace(runtime.dav, debug_log=debug)))


async def test_disabled_path_does_not_read_body_or_write(monkeypatch: pytest.MonkeyPatch) -> None:
    _prime(debug=False)

    async def boom_read(*_args: object, **_kwargs: object) -> str:
        raise AssertionError("关闭时不得读 body")

    async def boom_write(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("关闭时不得写日志")

    monkeypatch.setattr("meridian.dav.middleware._read_request_body", boom_read)
    monkeypatch.setattr("meridian.dav.middleware._try_write", boom_write)
    request = _request(b"<secret/>", factory=_Factory(_FakeSession()))

    async def call_next(_req: Request) -> Response:
        return Response(status_code=204)

    response = await dav_logging_middleware(request, call_next)
    assert response.status_code == 204
    assert getattr(request, "_body", None) is None


async def test_enabled_writes_truncated_body_without_authorization() -> None:
    _prime(debug=True)
    session = _FakeSession()
    huge = b"BEGIN:VCALENDAR\n" + b"X" * (BODY_CAP_BYTES + 10)
    token = "Basic " + base64.b64encode(f"user:{_CANARY}".encode()).decode("ascii")
    request = _request(
        huge,
        factory=_Factory(session),
        headers=[
            (b"authorization", token.encode("ascii")),
            (b"cookie", b"session=secret"),
            (b"depth", b"1"),
            (b"user-agent", b"iOS/18"),
        ],
        path="/dav/calendars/loong/",
    )

    async def call_next(req: Request) -> Response:
        req.state.dav_user_id = 9
        assert await req.body() == huge
        return Response(content=b"Y" * (BODY_CAP_BYTES + 3), status_code=207)

    response = await dav_logging_middleware(request, call_next)
    assert response.status_code == 207
    assert response.body == b"Y" * (BODY_CAP_BYTES + 3)
    assert len(session.added) == 1
    row = session.added[0]
    assert isinstance(row, DavRequestLog)
    assert row.user_id == 9
    assert row.method == "PROPFIND"
    assert row.path == "/dav/calendars/loong/"
    assert row.depth == "1"
    assert row.status_code == 207
    assert row.user_agent == "iOS/18"
    assert row.request_body.endswith(TRUNCATION_MARKER)
    assert row.response_body.endswith(TRUNCATION_MARKER)
    blob = " ".join(
        [
            row.method,
            row.path,
            row.depth or "",
            row.request_body,
            row.response_body,
            row.user_agent or "",
        ]
    )
    assert "authorization" not in blob.lower()
    assert "cookie" not in blob.lower()
    assert token not in blob
    assert _CANARY not in blob
    assert "DAV-PASSWORD" not in blob


async def test_logging_failure_does_not_fail_dav_request() -> None:
    _prime(debug=True)

    class BoomFactory:
        def __call__(self) -> object:
            raise RuntimeError("db down")

    request = _request(b"<propfind/>", factory=BoomFactory())

    async def call_next(_req: Request) -> Response:
        return Response(status_code=204)

    response = await dav_logging_middleware(request, call_next)
    assert response.status_code == 204


async def test_unauthenticated_request_stores_null_user_id() -> None:
    _prime(debug=True)
    session = _FakeSession()
    request = _request(b"", factory=_Factory(session), path="/dav/")

    async def call_next(_req: Request) -> Response:
        return Response(status_code=401)

    response = await dav_logging_middleware(request, call_next)
    assert response.status_code == 401
    row = session.added[0]
    assert isinstance(row, DavRequestLog)
    assert row.user_id is None
    assert row.status_code == 401
