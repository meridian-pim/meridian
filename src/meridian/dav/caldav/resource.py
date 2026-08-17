"""Calendar resource GET / HEAD / PUT / DELETE / PROPFIND (Phase 1.4)."""

from __future__ import annotations

from typing import Any

from starlette.requests import Request
from starlette.responses import Response

from meridian.core.errors import InvalidPayloadError, NotFoundError
from meridian.core.hashing import parse_etag_list
from meridian.core.ids import is_valid_href
from meridian.dav.compat.profiles import match_profile
from meridian.dav.compat.projection import project_calendar
from meridian.dav.deps import current_runtime, dav_compat_of, dav_root_of
from meridian.dav.methods import parse_xml_body, read_body
from meridian.dav.paths import collection_path, resource_path
from meridian.dav.views import collection_view, principal_view, resource_view
from meridian.dav.webdav.depth import parse_depth
from meridian.dav.webdav.multistatus import HrefResponse, multistatus_response
from meridian.dav.webdav.props import (
    PropContext,
    ResourceKind,
    evaluate_props,
    requested_prop_names,
)
from meridian.domain.collections.service import CollectionService
from meridian.domain.resources.repository import ResourceRepository
from meridian.domain.resources.schemas import WriteMeta
from meridian.domain.resources.service import ResourceService


async def get_resource(
    request: Request, session: Any, user: Any, path_user: str, slug: str, href: str
) -> Response:
    # Starlette registers HEAD on GET routes; keep the body empty for HEAD.
    return await _read_resource(
        request, session, user, slug, href, include_body=request.method != "HEAD"
    )


async def head_resource(
    request: Request, session: Any, user: Any, path_user: str, slug: str, href: str
) -> Response:
    return await _read_resource(request, session, user, slug, href, include_body=False)


async def put_resource(
    request: Request, session: Any, user: Any, path_user: str, slug: str, href: str
) -> Response:
    if not is_valid_href(href):
        raise InvalidPayloadError("非法 href", href=href)
    content_type = request.headers.get("content-type")
    if (
        content_type is not None
        and content_type.strip() != ""
        and "text/calendar" not in content_type.lower()
    ):
        return Response(status_code=415)
    body = await read_body(request)
    if not body:
        raise InvalidPayloadError("请求体为空")
    collection = await _calendar_collection(session, user, slug)
    runtime = await current_runtime(session)
    result = await ResourceService(runtime).put(
        session,
        collection_id=collection.id,
        href=href,
        raw_data=body,
        content_type=content_type,
        meta=_write_meta(request, user),
    )
    status = 201 if result.created else 204
    return Response(status_code=status, headers={"ETag": result.etag})


async def delete_resource(
    request: Request, session: Any, user: Any, path_user: str, slug: str, href: str
) -> Response:
    _collection, resource = await _live_resource(session, user, slug, href)
    runtime = await current_runtime(session)
    await ResourceService(runtime).delete(
        session,
        resource_id=resource.id,
        meta=_write_meta(request, user),
    )
    return Response(status_code=204)


async def propfind_resource(
    request: Request, session: Any, user: Any, path_user: str, slug: str, href: str
) -> Response:
    parse_depth(request.headers.get("depth"), default="0")
    collection, resource = await _live_resource(session, user, slug, href)
    root = await parse_xml_body(request)
    mode, names = requested_prop_names(root)
    dav_root = dav_root_of(request)
    runtime = await current_runtime(session)
    ctx = PropContext(
        kind=ResourceKind.RESOURCE,
        href=resource_path(path_user, slug, href, root=dav_root),
        principal=principal_view(user),
        dav_root=dav_root,
        collection=collection_view(collection, collection_path(path_user, slug, root=dav_root)),
        resource=resource_view(
            resource,
            include_data=True,
            calendar_data=_compat_calendar_data(request, resource.raw_data),
        ),
        max_resource_size=runtime.dav.max_resource_size,
        default_calendar_color=runtime.collections.default_calendar_color,
    )
    propstats = evaluate_props(names if mode == "prop" else None, ctx, mode=mode)
    return multistatus_response([HrefResponse(href=ctx.href, propstats=propstats)])


async def _calendar_collection(session: Any, user: Any, slug: str) -> Any:
    return await CollectionService().get_by_slug(session, user.id, "calendar", slug)


async def _live_resource(session: Any, user: Any, slug: str, href: str) -> tuple[Any, Any]:
    collection = await _calendar_collection(session, user, slug)
    resource = await ResourceRepository().get_by_href(session, collection.id, href)
    if resource is None or resource.deleted_at is not None:
        raise NotFoundError("资源不存在", href=href)
    return collection, resource


async def _read_resource(
    request: Request,
    session: Any,
    user: Any,
    slug: str,
    href: str,
    *,
    include_body: bool,
) -> Response:
    _collection, resource = await _live_resource(session, user, slug, href)
    if _if_none_match_hits(request.headers.get("if-none-match"), resource.etag):
        return Response(status_code=304, headers={"ETag": resource.etag})
    body = _response_body(request, resource.raw_data)
    headers = {
        "ETag": resource.etag,
        "Content-Type": f"text/calendar; charset=utf-8; component={resource.component_type}",
        "Content-Length": str(len(body)),
    }
    return Response(content=body if include_body else b"", headers=headers)


def _response_body(request: Request, raw: str) -> bytes:
    # ETag is the storage hash, not the projection hash, so Full and Compat
    # clients share concurrency (If-Match / If-None-Match) on the same resource.
    if dav_compat_of(request):
        projected = project_calendar(raw, match_profile(request.headers.get("user-agent")))
        return projected.encode("utf-8")
    return raw.encode("utf-8")


def _compat_calendar_data(request: Request, raw: str | None) -> str | None:
    if raw is None or not dav_compat_of(request):
        return None
    return project_calendar(raw, match_profile(request.headers.get("user-agent")))


def _if_none_match_hits(header: str | None, etag: str) -> bool:
    tags = parse_etag_list(header)
    if tags is None:
        return False
    return tags == ["*"] or etag in tags


def _write_meta(request: Request, user: Any) -> WriteMeta:
    compat = dav_compat_of(request)
    return WriteMeta(
        actor_type="user",
        actor_id=user.id,
        source="compat" if compat else "dav",
        client_info=request.headers.get("user-agent"),
        if_match=request.headers.get("if-match"),
        if_none_match=request.headers.get("if-none-match"),
        compat_merge=compat,
    )
