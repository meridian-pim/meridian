"""CalDAV sync-collection REPORT（RFC 6578）。"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from lxml import etree
from starlette.requests import Request
from starlette.responses import Response

from meridian.core.errors import InvalidPayloadError, InvalidSyncTokenError
from meridian.dav.caldav.report import requested_props, resource_href_response
from meridian.dav.deps import dav_root_of
from meridian.dav.paths import resource_path
from meridian.dav.webdav.multistatus import HrefResponse, multistatus_response
from meridian.dav.webdav.xml import NS_DAV, localname, namespace
from meridian.domain.collections.service import CollectionService
from meridian.domain.resources.repository import ResourceRepository
from meridian.domain.sync_journal.service import SyncChange, SyncJournalService

HrefBuilder = Callable[..., HrefResponse]


async def handle_sync_collection(
    request: Request,
    session: Any,
    user: Any,
    path_user: str,
    slug: str,
    root: etree._Element,
    *,
    collection_type: str = "calendar",
    home: str = "calendars",
    href_builder: HrefBuilder | None = None,
    parse_requested: Callable[[etree._Element], tuple[list[tuple[str, str]], etree._Element | None]]
    | None = None,
) -> Response:
    collection = await CollectionService().get_by_slug(session, user.id, collection_type, slug)
    token_text, level, limit = _parse_sync_request(root)
    if level != "1":
        raise InvalidPayloadError("仅支持 sync-level 1", value=level)
    parser = parse_requested or requested_props
    requested, calendar_data_el = parser(root)
    journal = SyncJournalService()
    builder = href_builder or _default_href_builder(home)
    if token_text == "":
        return await _initial_sync(
            request,
            session,
            user,
            path_user,
            slug,
            collection,
            requested,
            calendar_data_el,
            journal,
            builder,
            home=home,
            limit=limit,
            after_href=None,
        )
    after_seq, after_href = journal.decode_parts(token_text, collection)
    if after_href is not None:
        if after_seq != collection.sync_seq:
            raise InvalidSyncTokenError("初始同步分页已过期", token=token_text)
        return await _initial_sync(
            request,
            session,
            user,
            path_user,
            slug,
            collection,
            requested,
            calendar_data_el,
            journal,
            builder,
            home=home,
            limit=limit,
            after_href=after_href,
        )
    changes = await journal.list_since(session, collection.id, after_seq)
    collapsed, last_seq, truncated = collapse_changes(changes, after_seq=after_seq, limit=limit)
    responses = await _change_responses(
        request,
        session,
        user,
        path_user,
        slug,
        collection,
        collapsed,
        requested,
        calendar_data_el,
        builder,
        home=home,
    )
    token_seq = last_seq if truncated else collection.sync_seq
    return multistatus_response(
        responses,
        sync_token=journal.encode(collection.id, token_seq),
        truncated=truncated,
    )


def _default_href_builder(home: str) -> HrefBuilder:
    def _build(**kwargs: Any) -> HrefResponse:
        return resource_href_response(**kwargs, home=home)

    return _build


def collapse_changes(
    changes: list[SyncChange],
    *,
    after_seq: int,
    limit: int | None,
) -> tuple[list[SyncChange], int, bool]:
    """按 href 折叠为最终态。limit 作用于「新 href」数量，不可用 SQL LIMIT / 无条件 DISTINCT ON。"""
    results: dict[str, SyncChange] = {}
    last_seq = after_seq
    truncated = False
    for change in changes:
        if change.href not in results and limit is not None and len(results) >= limit:
            truncated = True
            break
        results[change.href] = change
        last_seq = change.seq
    return list(results.values()), last_seq, truncated


async def _initial_sync(
    request: Request,
    session: Any,
    user: Any,
    path_user: str,
    slug: str,
    collection: Any,
    requested: list[tuple[str, str]],
    calendar_data_el: etree._Element | None,
    journal: SyncJournalService,
    href_builder: HrefBuilder,
    *,
    home: str,
    limit: int | None,
    after_href: str | None,
) -> Response:
    live = list(await ResourceRepository().list_live(session, collection.id))
    live.sort(key=lambda row: str(row.href))
    if after_href is not None:
        live = [row for row in live if str(row.href) > after_href]
    truncated = limit is not None and len(live) > limit
    page = live[:limit] if limit is not None else live
    responses = [
        href_builder(
            request=request,
            user=user,
            path_user=path_user,
            slug=slug,
            collection=collection,
            resource=resource,
            requested=requested,
            calendar_data_el=calendar_data_el,
        )
        for resource in page
    ]
    cursor = str(page[-1].href) if truncated and page else None
    token = journal.encode(collection.id, collection.sync_seq, after_href=cursor)
    return multistatus_response(responses, sync_token=token, truncated=truncated)


async def _change_responses(
    request: Request,
    session: Any,
    user: Any,
    path_user: str,
    slug: str,
    collection: Any,
    changes: list[SyncChange],
    requested: list[tuple[str, str]],
    calendar_data_el: etree._Element | None,
    href_builder: HrefBuilder,
    *,
    home: str,
) -> list[HrefResponse]:
    dav_root = dav_root_of(request)
    repo = ResourceRepository()
    responses: list[HrefResponse] = []
    for change in changes:
        href = resource_path(path_user, slug, change.href, home=home, root=dav_root)
        if change.change_type == "delete":
            responses.append(HrefResponse(href=href, status=404))
            continue
        resource = await repo.get_by_href(session, collection.id, change.href)
        if resource is None or resource.deleted_at is not None:
            responses.append(HrefResponse(href=href, status=404))
            continue
        responses.append(
            href_builder(
                request=request,
                user=user,
                path_user=path_user,
                slug=slug,
                collection=collection,
                resource=resource,
                requested=requested,
                calendar_data_el=calendar_data_el,
            )
        )
    return responses


def _parse_sync_request(root: etree._Element) -> tuple[str, str, int | None]:
    token_el: etree._Element | None = None
    level_el: etree._Element | None = None
    limit_el: etree._Element | None = None
    for child in _elements(root):
        if namespace(child) != NS_DAV:
            continue
        loc = localname(child)
        if loc == "sync-token" and token_el is None:
            token_el = child
        elif loc == "sync-level" and level_el is None:
            level_el = child
        elif loc == "limit" and limit_el is None:
            limit_el = child
    if token_el is None or level_el is None:
        raise InvalidPayloadError("sync-collection 需要 sync-token 与 sync-level")
    level = (level_el.text or "").strip()
    if not level:
        raise InvalidPayloadError("sync-collection 需要 sync-level")
    limit = _parse_limit(limit_el)
    token_text = (token_el.text or "").strip()
    return token_text, level, limit


def _parse_limit(limit_el: etree._Element | None) -> int | None:
    if limit_el is None:
        return None
    for child in _elements(limit_el):
        if namespace(child) != NS_DAV or localname(child) != "nresults":
            continue
        raw = (child.text or "").strip()
        try:
            value = int(raw)
        except ValueError as exc:
            raise InvalidPayloadError("nresults 无效", value=raw) from exc
        if value < 1:
            raise InvalidPayloadError("nresults 必须为正整数", value=raw)
        return value
    raise InvalidPayloadError("limit 缺少 nresults")


def _elements(parent: etree._Element) -> list[etree._Element]:
    return [child for child in parent if isinstance(child.tag, str)]
