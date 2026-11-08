"""安全抓取 ICS URL，并将订阅地址与实际网络目标分开处理。"""

from __future__ import annotations  # noqa: I001 - 遵循仓库 AGENTS 的 from 导入顺序

from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit, urlunsplit
import asyncio
import ipaddress
import socket

import httpx

_MAX_REDIRECTS = 5
_BLOCKED_HOSTS = frozenset(
    {
        "metadata",
        "metadata.azure.internal",
        "metadata.google.internal",
        "metadata.google",
        "metadata.goog",
        "instance-data.ec2.internal",
        "metadata.tencentyun.com",
        "metadata.cloud.tencent.com",
        "metadata.aliyun.com",
        "metadata.oraclecloud.com",
    }
)
_BLOCKED_IPS = frozenset(
    {
        ipaddress.ip_address("100.100.100.200"),  # Alibaba Cloud metadata
        ipaddress.ip_address("168.63.129.16"),  # Azure platform virtual IP
        ipaddress.ip_address("fd00:ec2::254"),  # AWS IMDS IPv6 endpoint
    }
)


class IcsFeedError(Exception):
    """可安全展示给用户的 ICS 网络或响应错误，不包含完整订阅 URL。"""


@dataclass(frozen=True, slots=True)
class IcsFeedResponse:
    """一次 ICS GET 的受限响应。not_modified 表示服务端返回 304。"""

    body: bytes
    etag: str | None
    last_modified: str | None
    not_modified: bool = False


def normalize_ics_url(value: str) -> str:
    """校验 ICS 地址并将 webcal:// 转为 HTTPS。"""
    raw = value.strip()
    if not raw:
        raise IcsFeedError("ICS 地址不能为空")
    if len(raw) > 8192:
        raise IcsFeedError("ICS 地址超过长度上限")
    try:
        parts = urlsplit(raw)
        scheme = parts.scheme.casefold()
        if scheme == "webcal":
            scheme = "https"
        if scheme not in {"http", "https"}:
            raise IcsFeedError("ICS 地址只支持 HTTP、HTTPS 或 webcal")
        if parts.username is not None or parts.password is not None:
            raise IcsFeedError("ICS 地址不能在主机部分包含用户名或密码")
        if parts.fragment:
            raise IcsFeedError("ICS 地址不能包含片段标识")
        hostname = parts.hostname
        if hostname is None:
            raise IcsFeedError("ICS 地址缺少主机名")
        if "%" in hostname:
            raise IcsFeedError("ICS 地址不支持带作用域的 IP 地址")
        host = hostname.encode("idna").decode("ascii").rstrip(".").casefold()
        if not host:
            raise IcsFeedError("ICS 地址缺少主机名")
        port = parts.port
    except (UnicodeError, ValueError):
        raise IcsFeedError("ICS 地址格式无效") from None

    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if host in _BLOCKED_HOSTS or host.endswith(".metadata.google.internal"):
        raise IcsFeedError("不允许访问云平台元数据地址")
    if literal is not None:
        _assert_allowed_ip(literal)

    authority_host = f"[{host}]" if ":" in host else host
    default_port = 80 if scheme == "http" else 443
    authority = authority_host if port in (None, default_port) else f"{authority_host}:{port}"
    path = parts.path or "/"
    return urlunsplit((scheme, authority, path, parts.query, ""))


def redact_ics_url(value: str) -> str:
    """返回不含路径、查询参数或令牌的订阅地址摘要。"""
    try:
        normalized = normalize_ics_url(value)
        parts = urlsplit(normalized)
        return f"{parts.scheme}://{parts.netloc}/***"
    except IcsFeedError:
        return "（地址已隐藏）"


def ics_url_origin(value: str) -> str:
    """返回可存入普通外部源字段的无路径、无查询源站地址。"""
    normalized = normalize_ics_url(value)
    parts = urlsplit(normalized)
    return f"{parts.scheme}://{parts.netloc}/"


async def fetch_ics_feed(
    value: str,
    *,
    timeout_seconds: float,
    max_bytes: int,
    etag: str | None = None,
    last_modified: str | None = None,
) -> IcsFeedResponse:
    """抓取 ICS 响应，限制大小并逐跳校验、固定 DNS 解析结果。"""
    if max_bytes < 1:
        raise IcsFeedError("ICS 响应大小上限配置无效")
    current_url = normalize_ics_url(value)
    try:
        for redirect_count in range(_MAX_REDIRECTS + 1):
            headers: dict[str, str] = {}
            if redirect_count == 0:
                if etag:
                    headers["If-None-Match"] = etag
                if last_modified:
                    headers["If-Modified-Since"] = last_modified
            headers.update(
                {
                    "Accept": "text/calendar, text/plain;q=0.9, */*;q=0.1",
                    "Accept-Encoding": "identity",
                }
            )
            request_timeout = httpx.Timeout(timeout_seconds)
            request = httpx.Request(
                "GET",
                current_url,
                headers=headers,
                extensions={"timeout": request_timeout.as_dict()},
            )
            transport = _PinnedResolverTransport(max_bytes=max_bytes)
            try:
                response = await asyncio.wait_for(
                    transport.handle_async_request(request), timeout=timeout_seconds
                )
            finally:
                await transport.aclose()
            if response.status_code == 304:
                return IcsFeedResponse(
                    body=b"",
                    etag=_header_value(response.headers, "etag", max_length=1024) or etag,
                    last_modified=_header_value(response.headers, "last-modified", max_length=256)
                    or last_modified,
                    not_modified=True,
                )
            if response.status_code in {301, 302, 303, 307, 308}:
                location = response.headers.get("location")
                if location is None:
                    raise IcsFeedError("ICS 源返回了缺少目标地址的重定向")
                if redirect_count >= _MAX_REDIRECTS:
                    raise IcsFeedError("ICS 源的重定向次数超过上限")
                current_url = normalize_ics_url(urljoin(current_url, location))
                continue
            if response.status_code < 200 or response.status_code >= 300:
                raise IcsFeedError(f"ICS 源返回 HTTP {response.status_code}")
            return IcsFeedResponse(
                body=response.content,
                etag=_header_value(response.headers, "etag", max_length=1024),
                last_modified=_header_value(response.headers, "last-modified", max_length=256),
            )
    except IcsFeedError:
        raise
    except TimeoutError:
        raise IcsFeedError("连接 ICS 源超时") from None
    except httpx.TimeoutException:
        raise IcsFeedError("连接 ICS 源超时") from None
    except httpx.HTTPError:
        raise IcsFeedError("无法连接 ICS 源") from None
    except OSError:
        raise IcsFeedError("无法解析或连接 ICS 源") from None
    raise IcsFeedError("ICS 源重定向状态无效")


class _PinnedResolverTransport(httpx.AsyncBaseTransport):
    """每个请求单独建连接，并将域名固定到已校验的 DNS 地址。"""

    def __init__(self, *, max_bytes: int) -> None:
        self._max_bytes = max_bytes

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        parts = urlsplit(str(request.url))
        host = request.url.host
        port = request.url.port or (443 if parts.scheme == "https" else 80)
        address = await _resolve_and_validate(host, port)
        pinned_url = request.url.copy_with(host=address)
        headers = request.headers.copy()
        headers["Host"] = _format_authority(host, request.url.port, parts.scheme)
        extensions = dict(request.extensions)
        if parts.scheme == "https":
            extensions["sni_hostname"] = host
        pinned_request = httpx.Request(
            method=request.method,
            url=pinned_url,
            headers=headers,
            content=request.stream,
            extensions=extensions,
        )

        async with httpx.AsyncHTTPTransport(trust_env=False, retries=0, http2=False) as transport:
            response = await transport.handle_async_request(pinned_request)
            chunks: list[bytes] = []
            size = 0
            try:
                encoding = response.headers.get("content-encoding", "identity").casefold()
                if encoding not in {"", "identity"}:
                    raise IcsFeedError("ICS 源返回了不支持的压缩格式")
                declared_size = response.headers.get("content-length")
                if declared_size is not None:
                    try:
                        if int(declared_size) > self._max_bytes:
                            raise IcsFeedError("ICS 响应超过大小上限")
                    except ValueError:
                        raise IcsFeedError("ICS 源返回了无效的内容长度") from None
                async for chunk in response.aiter_raw():
                    size += len(chunk)
                    if size > self._max_bytes:
                        raise IcsFeedError("ICS 响应超过大小上限")
                    chunks.append(chunk)
            finally:
                await response.aclose()
        return httpx.Response(
            status_code=response.status_code,
            headers=response.headers,
            content=b"".join(chunks),
            request=request,
            extensions=response.extensions,
        )


async def _resolve_and_validate(host: str, port: int) -> str:
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        _assert_allowed_ip(literal)
        return str(literal)
    normalized_host = host.rstrip(".").casefold()
    if normalized_host in _BLOCKED_HOSTS or normalized_host.endswith(".metadata.google.internal"):
        raise IcsFeedError("不允许访问云平台元数据地址")
    try:
        loop = asyncio.get_running_loop()
        records = await loop.getaddrinfo(
            normalized_host,
            port,
            family=socket.AF_UNSPEC,
            type=socket.SOCK_STREAM,
        )
    except OSError:
        raise IcsFeedError("无法解析 ICS 源地址") from None
    addresses: list[str] = []
    for record in records:
        address = record[4][0]
        if not isinstance(address, str):
            raise IcsFeedError("ICS 源 DNS 响应包含无效地址")
        if address not in addresses:
            addresses.append(address)
    if not addresses:
        raise IcsFeedError("ICS 源地址没有可用的网络地址")
    parsed: list[ipaddress.IPv4Address | ipaddress.IPv6Address] = []
    for address in addresses:
        try:
            candidate = ipaddress.ip_address(address.split("%", 1)[0])
        except ValueError:
            raise IcsFeedError("ICS 源 DNS 响应包含无效地址") from None
        _assert_allowed_ip(candidate)
        parsed.append(candidate)
    return str(parsed[0])


def _assert_allowed_ip(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> None:
    """拒绝特殊用途目标，同时按用户决策允许一般私网与 ULA。"""
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    if (
        address.is_loopback
        or address.is_link_local
        or address.is_unspecified
        or address.is_multicast
        or address in _BLOCKED_IPS
    ):
        raise IcsFeedError("ICS 源解析到禁止访问的网络地址")


def _format_authority(host: str, port: int | None, scheme: str) -> str:
    """生成 TLS/HTTP Host 使用的原始域名 authority。"""
    authority_host = f"[{host}]" if ":" in host else host
    default_port = 443 if scheme == "https" else 80
    return authority_host if port is None or port == default_port else f"{authority_host}:{port}"


def _header_value(headers: httpx.Headers, name: str, *, max_length: int) -> str | None:
    value: object = headers.get(name)
    if not isinstance(value, str):
        return None
    if len(value) > max_length or "\r" in value or "\n" in value:
        return None
    return value
