"""CalDAV HTTP 客户端。"""

from __future__ import annotations

import httpx
import pytest
import respx

from meridian import __version__
from meridian.dav.webdav.xml import NS_CALDAV, localname, parse_xml, qn_dav
from meridian.sync.client import (
    CalDavClient,
    DavAuthError,
    DavClientError,
    DavTimeoutError,
    build_calendar_multiget,
    build_sync_collection,
)
from meridian.sync.multistatus import is_valid_sync_token_error

pytestmark = pytest.mark.unit

_BASE = "https://cal.example.com"
_CAL_URL = f"{_BASE}/dav/calendars/alice/work/"
_PASSWORD = "s3cret-pass"

_MULTISTATUS_207 = b"""<?xml version="1.0" encoding="utf-8"?>
<D:multistatus xmlns:D="DAV:">
  <D:response>
    <D:href>/dav/calendars/alice/work/event.ics</D:href>
    <D:propstat>
      <D:prop>
        <D:getetag>"abc"</D:getetag>
        <D:displayname>Event</D:displayname>
      </D:prop>
      <D:status>HTTP/1.1 200 OK</D:status>
    </D:propstat>
  </D:response>
</D:multistatus>
"""

_DIGEST_CHALLENGE = (
    'Digest realm="CalDAV", nonce="dcd98b7102dd2f0e8b11d0f600bfb0c093", algorithm=MD5, qop="auth"'
)


@pytest.fixture
def _instant_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _sleep(_delay: float) -> None:
        return None

    monkeypatch.setattr("meridian.sync.client.asyncio.sleep", _sleep)


def _client(
    *,
    username: str | None = None,
    password: str | None = None,
    max_retries: int = 3,
    max_response_bytes: int = 10_000_000,
) -> CalDavClient:
    return CalDavClient(
        base_url=_BASE,
        username=username,
        password=password,
        timeout_seconds=1.0,
        max_retries=max_retries,
        max_response_bytes=max_response_bytes,
    )


@respx.mock
async def test_propfind_parses_207() -> None:
    respx.route(method="PROPFIND", url=_CAL_URL).mock(
        return_value=httpx.Response(207, content=_MULTISTATUS_207)
    )
    async with _client() as client:
        parsed = await client.propfind(_CAL_URL, depth=1)
    assert len(parsed.responses) == 1
    assert parsed.responses[0].etag == '"abc"'
    assert parsed.responses[0].displayname == "Event"


@respx.mock
async def test_options_401_digest_then_success() -> None:
    def _handler(request: httpx.Request) -> httpx.Response:
        authorization = request.headers.get("authorization", "")
        if authorization.lower().startswith("digest "):
            return httpx.Response(200, headers={"DAV": "1, 2, calendar-access"})
        return httpx.Response(401, headers={"WWW-Authenticate": _DIGEST_CHALLENGE})

    respx.options(f"{_BASE}/dav/").mock(side_effect=_handler)
    async with _client(username="alice", password=_PASSWORD) as client:
        response = await client.options(f"{_BASE}/dav/")
    assert response.status_code == 200
    assert "calendar-access" in response.headers["DAV"]


@respx.mock
async def test_500_then_207_retries_then_success(_instant_sleep: None) -> None:
    respx.route(method="PROPFIND", url=_CAL_URL).mock(
        side_effect=[
            httpx.Response(500, content=b"oops"),
            httpx.Response(207, content=_MULTISTATUS_207),
        ]
    )
    async with _client(max_retries=3) as client:
        parsed = await client.propfind(_CAL_URL, depth=0)
    assert parsed.responses[0].etag == '"abc"'


@respx.mock
async def test_timeout_raises_after_retries(_instant_sleep: None) -> None:
    respx.route(method="PROPFIND", url=_CAL_URL).mock(
        side_effect=httpx.TimeoutException("timed out")
    )
    async with _client(max_retries=2) as client:
        with pytest.raises(DavTimeoutError) as caught:
            await client.propfind(_CAL_URL, depth=0)
    assert _PASSWORD not in str(caught.value)
    assert caught.value.detail.get("host") == "cal.example.com"


@respx.mock
async def test_401_basic_failure_does_not_leak_password() -> None:
    respx.route(method="PROPFIND", url=_CAL_URL).mock(
        return_value=httpx.Response(401, headers={"WWW-Authenticate": 'Basic realm="CalDAV"'})
    )
    async with _client(username="alice", password=_PASSWORD) as client:
        with pytest.raises(DavAuthError) as caught:
            await client.propfind(_CAL_URL, depth=0)
    message = str(caught.value)
    assert _PASSWORD not in message
    assert "alice" not in message
    assert caught.value.detail.get("status_code") == 401


@respx.mock
async def test_authenticated_redirect_does_not_forward_basic_credentials() -> None:
    redirect = respx.route(method="PROPFIND", url=_CAL_URL).mock(
        return_value=httpx.Response(302, headers={"Location": "https://attacker.example/steal"})
    )
    destination = respx.route(method="PROPFIND", url="https://attacker.example/steal").mock(
        return_value=httpx.Response(207, content=_MULTISTATUS_207)
    )

    async with _client(username="alice", password=_PASSWORD) as client:
        with pytest.raises(DavClientError, match="跨源"):
            await client.propfind(_CAL_URL, depth=0)

    assert redirect.called
    assert redirect.calls.last.request.headers["authorization"].startswith("Basic ")
    assert not destination.called


@respx.mock
async def test_authenticated_redirect_does_not_forward_digest_credentials() -> None:
    origin = respx.route(method="PROPFIND", url=_CAL_URL).mock(
        side_effect=[
            httpx.Response(401, headers={"WWW-Authenticate": _DIGEST_CHALLENGE}),
            httpx.Response(401, headers={"WWW-Authenticate": _DIGEST_CHALLENGE}),
            httpx.Response(302, headers={"Location": "https://attacker.example/steal"}),
        ]
    )
    destination = respx.route(method="PROPFIND", url="https://attacker.example/steal").mock(
        return_value=httpx.Response(207, content=_MULTISTATUS_207)
    )

    async with _client(username="alice", password=_PASSWORD) as client:
        with pytest.raises(DavClientError, match="跨源"):
            await client.propfind(_CAL_URL, depth=0)

    assert len(origin.calls) == 3
    assert origin.calls.last.request.headers["authorization"].startswith("Digest ")
    assert not destination.called


@respx.mock
async def test_same_origin_redirect_preserves_authenticated_caldav_access() -> None:
    origin = respx.route(method="PROPFIND", url=_CAL_URL).mock(
        return_value=httpx.Response(302, headers={"Location": "/dav/canonical/"})
    )
    target = respx.route(method="PROPFIND", url=f"{_BASE}/dav/canonical/").mock(
        return_value=httpx.Response(207, content=_MULTISTATUS_207)
    )

    async with _client(username="alice", password=_PASSWORD) as client:
        parsed = await client.propfind(_CAL_URL, depth=0)

    assert parsed.responses[0].etag == '"abc"'
    assert origin.called
    assert target.called
    assert target.calls.last.request.headers["authorization"].startswith("Basic ")


@respx.mock
async def test_authenticated_https_downgrade_redirect_is_rejected() -> None:
    origin = respx.route(method="PROPFIND", url=_CAL_URL).mock(
        return_value=httpx.Response(302, headers={"Location": "http://cal.example.com/dav/"})
    )
    destination = respx.route(method="PROPFIND", url="http://cal.example.com/dav/").mock(
        return_value=httpx.Response(207, content=_MULTISTATUS_207)
    )

    async with _client(username="alice", password=_PASSWORD) as client:
        with pytest.raises(DavClientError, match="跨源"):
            await client.propfind(_CAL_URL, depth=0)

    assert origin.called
    assert not destination.called


def test_build_sync_collection_empty_and_nonempty_token() -> None:
    empty = parse_xml(build_sync_collection(""))
    assert localname(empty) == "sync-collection"
    token_el = empty.find(qn_dav("sync-token"))
    assert token_el is not None
    assert not (token_el.text or "").strip()
    level = empty.find(qn_dav("sync-level"))
    assert level is not None
    assert level.text == "1"
    prop = empty.find(qn_dav("prop"))
    assert prop is not None
    assert prop.find(qn_dav("getetag")) is not None

    nonempty = parse_xml(build_sync_collection("http://example.com/ns/sync/7", limit=50))
    token_el = nonempty.find(qn_dav("sync-token"))
    assert token_el is not None
    assert token_el.text == "http://example.com/ns/sync/7"
    nresults = nonempty.find(f"{qn_dav('limit')}/{qn_dav('nresults')}")
    assert nresults is not None
    assert nresults.text == "50"


def test_build_calendar_multiget_hrefs() -> None:
    hrefs = ["/dav/calendars/alice/work/a.ics", "/dav/calendars/alice/work/b.ics"]
    root = parse_xml(build_calendar_multiget(hrefs))
    assert root.tag == f"{{{NS_CALDAV}}}calendar-multiget"
    assert [el.text for el in root.findall(qn_dav("href"))] == hrefs
    prop = root.find(qn_dav("prop"))
    assert prop is not None
    assert prop.find(qn_dav("getetag")) is not None
    assert prop.find(f"{{{NS_CALDAV}}}calendar-data") is not None


@respx.mock
async def test_content_length_over_max_raises() -> None:
    respx.route(method="PROPFIND", url=_CAL_URL).mock(
        return_value=httpx.Response(
            207,
            headers={"Content-Length": "100000"},
            content=_MULTISTATUS_207,
        )
    )
    async with _client(max_response_bytes=1000) as client:
        with pytest.raises(DavClientError, match="过大") as caught:
            await client.propfind(_CAL_URL, depth=0)
    assert caught.value.detail.get("status_code") == 207


@respx.mock
async def test_report_403_valid_sync_token_sets_detail() -> None:
    error_body = (
        b'<?xml version="1.0" encoding="utf-8"?>'
        b'<D:error xmlns:D="DAV:"><D:valid-sync-token/></D:error>'
    )
    assert is_valid_sync_token_error(403, error_body)
    respx.route(method="REPORT", url=_CAL_URL).mock(
        return_value=httpx.Response(403, content=error_body)
    )
    async with _client() as client:
        with pytest.raises(DavClientError) as caught:
            await client.report(_CAL_URL, build_sync_collection(""))
    assert caught.value.detail.get("valid_sync_token") is True
    assert caught.value.detail.get("status_code") == 403


@respx.mock
async def test_user_agent_header() -> None:
    route = respx.route(method="OPTIONS", url=f"{_BASE}/dav/").mock(
        return_value=httpx.Response(200)
    )
    async with _client() as client:
        await client.options(f"{_BASE}/dav/")
    assert route.called
    sent = route.calls.last.request
    assert sent.headers["user-agent"] == f"Meridian/{__version__}"
