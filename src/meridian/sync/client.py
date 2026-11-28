"""外部 CalDAV HTTP 客户端。

本模块是 L1 适配层：可以使用 httpx / lxml，禁止 import ``meridian.db`` 或 SQLAlchemy。
仅协议交互，不含发现流程与同步引擎。
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx

from meridian import __version__
from meridian.core.errors import MeridianError
from meridian.dav.webdav.xml import (
    NS_CALDAV,
    NS_CS,
    NS_DAV,
    NSMAP,
    element,
    subelement,
    tostring,
)
from meridian.sync.multistatus import MultiStatus, is_valid_sync_token_error, parse_multistatus

__all__ = [
    "CalDavClient",
    "DavAuthError",
    "DavClientError",
    "DavTimeoutError",
    "build_calendar_multiget",
    "build_propfind",
    "build_sync_collection",
]

_XML_CONTENT_TYPE = "application/xml; charset=utf-8"
_RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})
_REDIRECT_STATUS = frozenset({301, 302, 303, 307, 308})
_DEFAULT_TIMEOUT = 30.0
_DEFAULT_MAX_RETRIES = 3
_DEFAULT_MAX_RESPONSE_BYTES = 10_000_000
_MAX_REDIRECTS = 5
_RETRY_BACKOFF_START = 0.2
_BODY_SNIPPET_CHARS = 200
_DEFAULT_PROPFIND_PROPS: tuple[tuple[str, str], ...] = (
    (NS_DAV, "resourcetype"),
    (NS_DAV, "displayname"),
    (NS_DAV, "getetag"),
    (NS_DAV, "sync-token"),
    (NS_CS, "getctag"),
)


class DavClientError(MeridianError):
    """远端 CalDAV 请求失败。"""

    code = "external_sync_failed"

    def __init__(self, message: str, **detail: Any) -> None:
        super().__init__(message, **detail)


class DavAuthError(DavClientError):
    """远端返回 HTTP 401。"""


class DavTimeoutError(DavClientError):
    """远端连接或读取超时。"""


@dataclass(slots=True)
class _RawResponse:
    status_code: int
    headers: httpx.Headers
    content: bytes
    url: httpx.URL


def build_propfind(props: Sequence[tuple[str, str]]) -> bytes:
    """构造 ``PROPFIND`` 请求体，每项为 ``(namespace, localname)``。"""

    root = element(NS_DAV, "propfind", nsmap=NSMAP)
    prop_el = subelement(root, NS_DAV, "prop")
    for ns, name in props:
        subelement(prop_el, ns, name)
    return tostring(root)


def build_sync_collection(
    sync_token: str,
    *,
    sync_level: int = 1,
    limit: int | None = None,
) -> bytes:
    """构造 ``DAV:sync-collection`` REPORT 体。空 token 表示初始同步。"""

    root = element(NS_DAV, "sync-collection", nsmap=NSMAP)
    if sync_token:
        subelement(root, NS_DAV, "sync-token", sync_token)
    else:
        subelement(root, NS_DAV, "sync-token")
    subelement(root, NS_DAV, "sync-level", str(sync_level))
    if limit is not None:
        limit_el = subelement(root, NS_DAV, "limit")
        subelement(limit_el, NS_DAV, "nresults", str(limit))
    prop_el = subelement(root, NS_DAV, "prop")
    subelement(prop_el, NS_DAV, "getetag")
    return tostring(root)


def build_calendar_multiget(hrefs: Sequence[str]) -> bytes:
    """构造 ``CalDAV:calendar-multiget`` REPORT 体。"""

    root = element(NS_CALDAV, "calendar-multiget", nsmap=NSMAP)
    prop_el = subelement(root, NS_DAV, "prop")
    subelement(prop_el, NS_DAV, "getetag")
    subelement(prop_el, NS_CALDAV, "calendar-data")
    for href in hrefs:
        subelement(root, NS_DAV, "href", href)
    return tostring(root)


class CalDavClient:
    """基于 httpx 的最小 CalDAV 客户端（OPTIONS / PROPFIND / REPORT / GET）。"""

    def __init__(
        self,
        *,
        base_url: str,
        username: str | None = None,
        password: str | None = None,
        timeout_seconds: float = _DEFAULT_TIMEOUT,
        max_retries: int = _DEFAULT_MAX_RETRIES,
        max_response_bytes: int = _DEFAULT_MAX_RESPONSE_BYTES,
        user_agent: str | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._base_url = base_url
        self._username = username
        self._password = password if username is not None else None
        self._timeout = httpx.Timeout(timeout_seconds)
        self._max_retries = max_retries
        self._max_response_bytes = max_response_bytes
        self._user_agent = user_agent or f"Meridian/{__version__}"
        self._owns_client = client is None
        self._auth: httpx.Auth | None = None
        if username is not None:
            self._auth = httpx.BasicAuth(username, password or "")
        self._client = client or httpx.AsyncClient(
            base_url=base_url,
            timeout=self._timeout,
            follow_redirects=False,
            max_redirects=_MAX_REDIRECTS,
            headers={"User-Agent": self._user_agent},
            trust_env=False,
        )

    def __repr__(self) -> str:
        return f"CalDavClient(base_url={self._base_url!r})"

    async def __aenter__(self) -> CalDavClient:
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        """关闭自有的 httpx 客户端；注入的客户端不关闭。"""

        if self._owns_client:
            await self._client.aclose()

    async def options(self, url: str) -> httpx.Response:
        raw = await self._request("OPTIONS", url)
        return httpx.Response(raw.status_code, headers=raw.headers, content=raw.content)

    async def propfind(
        self,
        url: str,
        *,
        depth: int | str,
        body: bytes | None = None,
    ) -> MultiStatus:
        payload = body if body is not None else build_propfind(_DEFAULT_PROPFIND_PROPS)
        raw = await self._request(
            "PROPFIND",
            url,
            headers={
                "Depth": str(depth),
                "Content-Type": _XML_CONTENT_TYPE,
            },
            content=payload,
        )
        self._ensure_multistatus(raw)
        return parse_multistatus(raw.content)

    async def report(self, url: str, body: bytes) -> MultiStatus:
        raw = await self._request(
            "REPORT",
            url,
            headers={"Content-Type": _XML_CONTENT_TYPE},
            content=body,
        )
        self._ensure_multistatus(raw)
        return parse_multistatus(raw.content)

    async def get(self, url: str) -> bytes:
        raw = await self._request("GET", url)
        if raw.status_code != 200:
            raise self._http_error(raw, "远端 GET 失败")
        return raw.content

    async def _request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        content: bytes | None = None,
    ) -> _RawResponse:
        attempt = 0
        digest_upgraded = False
        while True:
            try:
                raw = await self._send_follow_redirects(
                    method, url, headers=headers, content=content
                )
            except httpx.TimeoutException as exc:
                if attempt >= self._max_retries:
                    raise DavTimeoutError("远端请求超时", **self._url_detail(url)) from exc
                await asyncio.sleep(_RETRY_BACKOFF_START * (2**attempt))
                attempt += 1
                continue
            except httpx.ConnectError as exc:
                if attempt >= self._max_retries:
                    raise DavClientError("无法连接远端", **self._url_detail(url)) from exc
                await asyncio.sleep(_RETRY_BACKOFF_START * (2**attempt))
                attempt += 1
                continue

            if self._maybe_upgrade_digest(raw, already_upgraded=digest_upgraded):
                digest_upgraded = True
                continue

            if raw.status_code in _RETRYABLE_STATUS and attempt < self._max_retries:
                await asyncio.sleep(_RETRY_BACKOFF_START * (2**attempt))
                attempt += 1
                continue

            if raw.status_code == 401:
                raise self._auth_error(raw.url)
            return raw

    async def _send_follow_redirects(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None,
        content: bytes | None,
    ) -> _RawResponse:
        current = url
        hops = 0
        while True:
            raw = await self._send_once(method, current, headers=headers, content=content)
            if raw.status_code not in _REDIRECT_STATUS:
                return raw
            location = raw.headers.get("location")
            if not location:
                return raw
            if hops >= _MAX_REDIRECTS:
                raise DavClientError(
                    "远端重定向过多", status_code=raw.status_code, **self._url_detail(current)
                )
            next_url = raw.url.join(location)
            if self._auth is not None and not _same_origin(raw.url, next_url):
                raise DavClientError(
                    "拒绝跨源重定向以保护 CalDAV 凭据",
                    status_code=raw.status_code,
                    **self._url_detail(raw.url),
                )
            current = str(next_url)
            hops += 1

    async def _send_once(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None,
        content: bytes | None,
    ) -> _RawResponse:
        request_headers = {"User-Agent": self._user_agent}
        if headers:
            request_headers.update(headers)
        request = self._client.build_request(
            method,
            url,
            headers=request_headers,
            content=content,
        )
        response = await self._client.send(
            request,
            stream=True,
            auth=self._auth,
            follow_redirects=False,
        )
        try:
            self._reject_oversize_declared(response)
            body = await self._read_limited(response)
            return _RawResponse(
                status_code=response.status_code,
                headers=httpx.Headers(response.headers),
                content=body,
                url=response.url,
            )
        finally:
            await response.aclose()

    def _reject_oversize_declared(self, response: httpx.Response) -> None:
        declared = response.headers.get("content-length")
        if declared is None:
            return
        try:
            length = int(declared)
        except ValueError:
            return
        if length > self._max_response_bytes:
            raise DavClientError(
                "远端响应过大",
                status_code=response.status_code,
                **self._url_detail(response.url),
            )

    async def _read_limited(self, response: httpx.Response) -> bytes:
        chunks: list[bytes] = []
        total = 0
        async for chunk in response.aiter_bytes():
            total += len(chunk)
            if total > self._max_response_bytes:
                raise DavClientError(
                    "远端响应过大",
                    status_code=response.status_code,
                    **self._url_detail(response.url),
                )
            chunks.append(chunk)
        return b"".join(chunks)

    def _maybe_upgrade_digest(self, raw: _RawResponse, *, already_upgraded: bool) -> bool:
        if already_upgraded or raw.status_code != 401 or self._username is None:
            return False
        if isinstance(self._auth, httpx.DigestAuth):
            return False
        if not _www_authenticate_has_digest(raw.headers):
            return False
        self._auth = httpx.DigestAuth(self._username, self._password or "")
        return True

    def _ensure_multistatus(self, raw: _RawResponse) -> None:
        if raw.status_code == 207:
            return
        raise self._http_error(raw, "远端返回非 Multi-Status 响应")

    def _auth_error(self, url: httpx.URL | str) -> DavAuthError:
        return DavAuthError("远端认证失败", status_code=401, **self._url_detail(url))

    def _http_error(self, raw: _RawResponse, message: str) -> DavClientError:
        detail = self._url_detail(raw.url)
        if is_valid_sync_token_error(raw.status_code, raw.content):
            detail["valid_sync_token"] = True
        snippet = _body_snippet(raw.content)
        if snippet:
            detail["body"] = snippet
        return DavClientError(message, status_code=raw.status_code, **detail)

    def _url_detail(self, url: httpx.URL | str) -> dict[str, Any]:
        parsed = url if isinstance(url, httpx.URL) else httpx.URL(url)
        if not parsed.host:
            parsed = httpx.URL(self._base_url).join(str(url))
        host = parsed.host or urlparse(self._base_url).hostname or ""
        return {"host": host, "path": parsed.path}


def _www_authenticate_has_digest(headers: httpx.Headers) -> bool:
    values = headers.get_list("www-authenticate")
    return any("digest" in value.lower() for value in values)


def _same_origin(left: httpx.URL, right: httpx.URL) -> bool:
    """比较 URL 的 scheme、主机与有效端口。"""

    def effective_port(url: httpx.URL) -> int | None:
        if url.port is not None:
            return url.port
        return {"http": 80, "https": 443}.get(url.scheme)

    return (
        left.scheme.lower(),
        (left.host or "").lower(),
        effective_port(left),
    ) == (
        right.scheme.lower(),
        (right.host or "").lower(),
        effective_port(right),
    )


def _body_snippet(content: bytes, limit: int = _BODY_SNIPPET_CHARS) -> str:
    if not content:
        return ""
    return content[:limit].decode("utf-8", errors="replace")
