"""远端日历成员列举与 calendar-multiget 拉取。

复用 sync 客户端构造体与引擎中的列举模式；只读远端，不写 sync-token。
本模块是 L1 适配层：可用 httpx，禁止 import ``meridian.db``。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import httpx

from meridian.dav.webdav.xml import NS_DAV
from meridian.sync.client import (
    CalDavClient,
    DavClientError,
    build_calendar_multiget,
    build_propfind,
    build_sync_collection,
)
from meridian.sync.multistatus import MsResponse, MultiStatus

__all__ = ["RemoteMember", "fetch_calendar_bodies", "list_calendar_members"]

_ETAG_PROPS: tuple[tuple[str, str], ...] = (
    (NS_DAV, "getetag"),
    (NS_DAV, "resourcetype"),
)


@dataclass(frozen=True, slots=True)
class RemoteMember:
    """远端日历内的一个资源成员（不含 collection 自身）。"""

    href: str
    etag: str | None
    body: bytes | None = None


async def list_calendar_members(
    client: CalDavClient,
    collection_url: str,
    *,
    prefer_sync_collection: bool = True,
    max_members: int | None = None,
) -> list[RemoteMember]:
    """列举远端日历成员。优先空 token 的 sync-collection，失败则 PROPFIND Depth:1。

    ``max_members`` 仅截断本轮列举（用于配合运行时资源上限），不表示远端已穷尽。
    """
    listing: MultiStatus | None = None
    if prefer_sync_collection:
        listing = await _try_sync_listing(client, collection_url)
    if listing is None:
        listing = await client.propfind(
            collection_url,
            depth=1,
            body=build_propfind(_ETAG_PROPS),
        )
        return _members_from_listing(listing, collection_url, max_members=max_members)

    members = _members_from_listing(listing, collection_url, max_members=max_members)
    token = listing.sync_token or ""
    while listing.truncated and token and (max_members is None or len(members) < max_members):
        listing = await client.report(collection_url, build_sync_collection(token))
        members.extend(
            _members_from_listing(
                listing,
                collection_url,
                max_members=None if max_members is None else max_members - len(members),
            )
        )
        token = listing.sync_token or ""
    return members


async def fetch_calendar_bodies(
    client: CalDavClient,
    collection_url: str,
    hrefs: Sequence[str],
    *,
    batch_size: int,
) -> dict[str, bytes]:
    """按批 calendar-multiget 拉取 ICS；缺省项回落单资源 GET。"""
    if not hrefs:
        return {}
    size = max(1, batch_size)
    got: dict[str, bytes] = {}
    pending = list(hrefs)
    while pending:
        batch = pending[:size]
        pending = pending[size:]
        got.update(await _multiget_or_get(client, collection_url, batch))
    return got


async def _try_sync_listing(client: CalDavClient, collection_url: str) -> MultiStatus | None:
    try:
        return await client.report(collection_url, build_sync_collection(""))
    except DavClientError:
        return None


async def _multiget_or_get(
    client: CalDavClient,
    collection_url: str,
    hrefs: Sequence[str],
) -> dict[str, bytes]:
    try:
        parsed = await client.report(collection_url, build_calendar_multiget(hrefs))
    except DavClientError:
        return await _get_each(client, hrefs)
    got: dict[str, bytes] = {}
    missing: list[str] = []
    for href in hrefs:
        resp = _lookup_response(parsed.responses, href)
        if resp is None or resp.is_deleted or resp.status >= 400:
            missing.append(href)
            continue
        if resp.calendar_data is None:
            missing.append(href)
            continue
        got[href] = resp.calendar_data.encode("utf-8")
    if missing:
        got.update(await _get_each(client, missing))
    return got


async def _get_each(client: CalDavClient, hrefs: Sequence[str]) -> dict[str, bytes]:
    got: dict[str, bytes] = {}
    for href in hrefs:
        try:
            body = await client.get(href)
        except DavClientError as exc:
            status = exc.detail.get("status_code")
            if status in {404, 410}:
                continue
            raise
        got[href] = body
    return got


def _members_from_listing(
    listing: MultiStatus,
    collection_url: str,
    *,
    max_members: int | None,
) -> list[RemoteMember]:
    members: list[RemoteMember] = []
    for resp in listing.responses:
        if max_members is not None and len(members) >= max_members:
            break
        if not resp.href.strip():
            continue
        if resp.is_collection or resp.is_calendar or _is_self(resp, collection_url):
            continue
        if resp.is_deleted or resp.status >= 400:
            continue
        body = resp.calendar_data.encode("utf-8") if resp.calendar_data is not None else None
        members.append(RemoteMember(href=resp.href.strip(), etag=resp.etag, body=body))
    return members


def _is_self(resp: MsResponse, collection_url: str) -> bool:
    return _path_key(resp.href) == _path_key(collection_url)


def _path_key(href: str) -> str:
    raw = href.strip().split("?", 1)[0].split("#", 1)[0]
    if not raw:
        return "/"
    parsed = httpx.URL(raw)
    path = parsed.path or raw
    collapsed = path.rstrip("/")
    return collapsed or "/"


def _lookup_response(responses: tuple[MsResponse, ...], href: str) -> MsResponse | None:
    stripped = href.strip()
    for resp in responses:
        if resp.href.strip() == stripped:
            return resp
    key = _path_key(href)
    for resp in responses:
        if _path_key(resp.href) == key:
            return resp
    return None
