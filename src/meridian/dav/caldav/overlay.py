"""CalDAV 覆盖后视图：合成成员、特权上下文、PUT/DELETE 解释成 OverlayService。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from starlette.requests import Request

from meridian.core.clock import get_clock
from meridian.core.errors import InvalidPayloadError, NotFoundError, PreconditionFailedError
from meridian.core.hashing import parse_etag_list
from meridian.dav.compat.profiles import match_profile
from meridian.dav.compat.projection import project_calendar
from meridian.dav.deps import dav_compat_of, dav_show_original_of
from meridian.dav.views import collection_view
from meridian.dav.webdav.props import CollectionView, PropContext
from meridian.db.types import OverlayScope
from meridian.domain.events.write import range_start_from_recurrence_id
from meridian.domain.overlay.apply import view_etag
from meridian.domain.overlay.schemas import OverlayKind, OverlayRow, OverlayView
from meridian.domain.overlay.service import OverlayService
from meridian.domain.overlay.synthesize import (
    overlay_add_href,
    plan_overlay_put,
    synthesize_add_row,
    synthesize_calendar,
)
from meridian.domain.resources.repository import ResourceRepository
from meridian.formats.ical.parse import parse as parse_ical


@dataclass
class OverlayResource:
    """Duck-typed DavResource：合成 ICS / ETag / overlay-add href。"""

    href: str
    etag: str
    content_type: str
    size_bytes: int
    component_type: str
    updated_at: datetime
    raw_data: str
    uid: str
    collection_id: int
    overlay_rows: tuple[OverlayRow, ...]
    id: int = 0
    deleted_at: datetime | None = None
    source_raw: str | None = None


def applies_overlay_view(collection: Any, show_original: bool) -> bool:
    if show_original:
        return False
    source = str(getattr(collection, "source_type", "local"))
    ctype = str(getattr(collection, "type", "calendar"))
    return source != "local" and ctype == "calendar"


async def dav_collection_view(
    request: Request,
    session: Any,
    user: Any,
    collection: Any,
    href: str,
) -> CollectionView:
    show_original = dav_show_original_of(request)
    overlay_rev = 0
    if applies_overlay_view(collection, show_original):
        overlay_rev = await OverlayService().collection_rev(session, user.id, collection.id)
    return collection_view(collection, href, overlay_rev=overlay_rev, show_original=show_original)


def attach_overlay_flags(ctx: PropContext, coll_view: CollectionView) -> PropContext:
    ctx.overlay_rev = coll_view.overlay_rev
    ctx.show_original = coll_view.show_original
    return ctx


def project_view_text(request: Request, text: str) -> str:
    if not dav_compat_of(request):
        return text
    projected = project_calendar(text, match_profile(request.headers.get("user-agent")))
    return projected if isinstance(projected, str) else str(projected)


async def list_view_members(
    request: Request,
    session: Any,
    user: Any,
    collection: Any,
    *,
    default_tzid: str,
) -> list[Any]:
    live = list(await ResourceRepository().list_live(session, collection.id))
    show_original = dav_show_original_of(request)
    if not applies_overlay_view(collection, show_original):
        return live
    overlay = OverlayService()
    views = await overlay.views_for_collections(session, user.id, [collection.id])
    members: list[Any] = []
    dav_uids = {str(resource.uid or "") for resource in live}
    for resource in live:
        view = views.get((collection.id, str(resource.uid or "")), OverlayView())
        if not _fully_hidden(view.rows):
            members.append(_wrap_dav_resource(resource, view, default_tzid=default_tzid))
    for (_collection_id, uid), view in views.items():
        if uid in dav_uids:
            continue
        for row in view.rows:
            if row.kind == OverlayKind.ADD:
                members.append(_wrap_add_resource(row, view, default_tzid=default_tzid))
    members.sort(key=lambda item: str(item.href))
    return members


async def resolve_view_resource(
    request: Request,
    session: Any,
    user: Any,
    collection: Any,
    href: str,
    *,
    default_tzid: str,
) -> Any:
    repo = ResourceRepository()
    resource = await repo.get_by_href(session, collection.id, href)
    show_original = dav_show_original_of(request)
    overlay_on = applies_overlay_view(collection, show_original)
    if resource is not None and resource.deleted_at is None:
        if not overlay_on:
            return resource
        overlay = OverlayService()
        uid = str(resource.uid or "")
        view = await overlay.view_for_uid(session, user.id, collection.id, uid)
        if _fully_hidden(view.rows):
            raise NotFoundError("资源不存在", href=href)
        return _wrap_dav_resource(resource, view, default_tzid=default_tzid)
    if overlay_on:
        views = await OverlayService().views_for_collections(session, user.id, [collection.id])
        for (_collection_id, uid), view in views.items():
            if overlay_add_href(uid) != href:
                continue
            for row in view.rows:
                if row.kind == OverlayKind.ADD:
                    return _wrap_add_resource(row, view, default_tzid=default_tzid)
    raise NotFoundError("资源不存在", href=href)


async def put_overlay(
    session: Any,
    user: Any,
    collection: Any,
    href: str,
    body: bytes,
    *,
    default_tzid: str,
    if_match: str | None,
    if_none_match: str | None,
) -> tuple[bool, str, str]:
    """把 PUT 解释成 overlay。返回 (created, etag, canonical_href)。"""
    incoming = parse_ical(body, default_tzid=default_tzid)
    overlay = OverlayService()
    await overlay.lock_collection(session, user.id, collection.id)
    repo = ResourceRepository()
    dav_row = await repo.get_by_href(session, collection.id, href)
    if dav_row is not None and dav_row.deleted_at is not None:
        dav_row = None
    add_row = await _add_by_href(overlay, session, user.id, collection.id, href)
    if add_row is None:
        add_row = await _add_by_uid(overlay, session, user.id, collection.id, incoming.uid)
    if dav_row is None:
        dav_row = await repo.get_live_by_uid(session, collection.id, incoming.uid)

    if dav_row is not None and dav_row.uid and dav_row.uid != incoming.uid:
        raise InvalidPayloadError("UID 与已有资源不一致", href=href)

    original = None
    view_parsed = None
    live = False
    current_etag = view_etag(None, 0)
    canonical_href = overlay_add_href(incoming.uid)
    resource_id = None
    if dav_row is not None:
        live = True
        original = parse_ical(dav_row.raw_data, default_tzid=default_tzid)
        synthesized, rev = await overlay.synthesize_raw(
            session,
            user.id,
            collection.id,
            str(dav_row.uid),
            dav_row.raw_data,
            default_tzid=default_tzid,
        )
        view_parsed = parse_ical(synthesized, default_tzid=default_tzid)
        current_etag = view_etag(dav_row.etag, rev)
        canonical_href = dav_row.href
        resource_id = dav_row.id
    elif add_row is not None:
        live = True
        synthesized, rev = await overlay.synthesize_add(
            session, user.id, add_row, default_tzid=default_tzid
        )
        view_parsed = parse_ical(synthesized, default_tzid=default_tzid)
        current_etag = view_etag(None, rev)
        canonical_href = overlay_add_href(add_row.uid)

    _check_put_preconditions(
        live=live, current_etag=current_etag, if_match=if_match, if_none_match=if_none_match
    )
    plan = plan_overlay_put(original=original, incoming=incoming, view=view_parsed)
    created = plan.is_add and add_row is None and dav_row is None
    if plan.is_add:
        if add_row is None:
            add_row = await overlay.add(
                session,
                user.id,
                collection_id=collection.id,
                patch=plan.patch,
                uid=plan.uid,
                component_type=plan.component_type,
            )
        elif plan.patch:
            await overlay.upsert_patch(
                session,
                user.id,
                collection_id=collection.id,
                uid=plan.uid,
                patch=plan.patch,
                scope="all",
                resource_id=resource_id,
                component_type=plan.component_type,
            )
    else:
        if plan.patch:
            await overlay.upsert_patch(
                session,
                user.id,
                collection_id=collection.id,
                uid=plan.uid,
                patch=plan.patch,
                scope="all",
                resource_id=resource_id,
                component_type=plan.component_type,
            )
        for hide in plan.hides:
            range_start = None
            if hide.scope == "this_and_future":
                range_start = range_start_from_recurrence_id(hide.recurrence_id)
            await overlay.hide(
                session,
                user.id,
                collection_id=collection.id,
                uid=plan.uid,
                scope=hide.scope,
                recurrence_id=hide.recurrence_id if hide.scope == "this" else None,
                range_start=range_start,
                resource_id=resource_id,
                component_type=plan.component_type,
            )
    rev = await overlay.max_rev_for_uid(session, user.id, collection.id, plan.uid)
    original_etag = None if dav_row is None else dav_row.etag
    return created, view_etag(original_etag, rev), canonical_href


async def delete_overlay(
    session: Any,
    user: Any,
    collection: Any,
    resource: Any,
    *,
    if_match: str | None,
) -> None:
    overlay = OverlayService()
    current = getattr(resource, "etag", None) or view_etag(None, 0)
    _check_match(current, if_match)
    uid = str(getattr(resource, "uid", "") or "")
    component_type = str(getattr(resource, "component_type", "VEVENT"))
    resource_id = getattr(resource, "id", 0) or None
    if int(getattr(resource, "id", 0) or 0) <= 0:
        await overlay.clear(
            session,
            user.id,
            collection_id=collection.id,
            uid=uid,
            component_type=component_type,
        )
        return
    await overlay.hide(
        session,
        user.id,
        collection_id=collection.id,
        uid=uid,
        scope="all",
        resource_id=resource_id,
        component_type=component_type,
    )


def _wrap_dav_resource(
    resource: Any,
    view: OverlayView,
    *,
    default_tzid: str,
) -> OverlayResource:
    uid = str(resource.uid or "")
    text = synthesize_calendar(resource.raw_data, resource.collection_id, view.rows, default_tzid)
    encoded = text.encode("utf-8")
    return OverlayResource(
        href=resource.href,
        etag=view_etag(resource.etag, view.revision),
        content_type=resource.content_type,
        size_bytes=len(encoded),
        component_type=resource.component_type,
        updated_at=resource.updated_at,
        raw_data=text,
        uid=uid,
        collection_id=resource.collection_id,
        overlay_rows=tuple(view.rows),
        id=int(resource.id),
        source_raw=resource.raw_data,
    )


def _wrap_add_resource(
    row: OverlayRow,
    view: OverlayView,
    *,
    default_tzid: str,
) -> OverlayResource:
    text = synthesize_add_row(row, view.rows, default_tzid)
    encoded = text.encode("utf-8")
    component_type = str(row.patch.get("component_type") or "VEVENT")
    updated = row.updated_at or get_clock().now()
    return OverlayResource(
        href=overlay_add_href(row.uid),
        etag=view_etag(None, view.revision),
        content_type="text/calendar",
        size_bytes=len(encoded),
        component_type=component_type,
        updated_at=updated,
        raw_data=text,
        uid=row.uid,
        collection_id=row.collection_id,
        overlay_rows=tuple(view.rows),
        id=0,
        source_raw=None,
    )


async def _add_by_href(
    overlay: OverlayService, session: Any, user_id: int, collection_id: int, href: str
) -> OverlayRow | None:
    for row in await overlay.list_adds_for_collection(session, user_id, collection_id):
        if overlay_add_href(row.uid) == href:
            return row
    return None


async def _add_by_uid(
    overlay: OverlayService, session: Any, user_id: int, collection_id: int, uid: str
) -> OverlayRow | None:
    for row in await overlay.list_adds_for_collection(session, user_id, collection_id):
        if row.uid == uid:
            return row
    return None


def _fully_hidden(rows: list[OverlayRow]) -> bool:
    """OverlayKind.HIDE + OverlayScope.ALL：覆盖后视图视同已删，不列入成员 / GET 404。"""
    return any(row.kind == OverlayKind.HIDE and row.scope == OverlayScope.ALL for row in rows)


def _check_put_preconditions(
    *,
    live: bool,
    current_etag: str | None,
    if_match: str | None,
    if_none_match: str | None,
) -> None:
    none_tags = parse_etag_list(if_none_match)
    match_tags = parse_etag_list(if_match)
    if none_tags == ["*"] and live:
        raise PreconditionFailedError("If-None-Match:* 但资源已存在")
    if match_tags is not None:
        if not live:
            raise PreconditionFailedError("If-Match 指向不存在的资源")
        if match_tags != ["*"] and (current_etag is None or current_etag not in match_tags):
            raise PreconditionFailedError("etag 不匹配", expected=current_etag)


def _check_match(current_etag: str, if_match: str | None) -> None:
    match_tags = parse_etag_list(if_match)
    if match_tags is None:
        return
    if match_tags != ["*"] and current_etag not in match_tags:
        raise PreconditionFailedError("etag 不匹配", expected=current_etag)
