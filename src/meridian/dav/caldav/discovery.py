"""CalDAV service discovery (Phase 1.2).

Handlers for ``{root}/``, ``{root}/principals/{user}/``, ``{root}/calendars/{user}/``.
"""

from __future__ import annotations

from typing import Any

from starlette.requests import Request
from starlette.responses import Response

from meridian.dav.caldav.overlay import dav_collection_view
from meridian.dav.deps import current_runtime, dav_root_of
from meridian.dav.methods import parse_xml_body
from meridian.dav.paths import calendar_home_path, collection_path, principal_path
from meridian.dav.views import principal_view
from meridian.dav.webdav.depth import parse_depth
from meridian.dav.webdav.multistatus import HrefResponse, multistatus_response
from meridian.dav.webdav.props import (
    PropContext,
    ResourceKind,
    evaluate_props,
    requested_prop_names,
)
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import CollectionService


def _eval_one(ctx: PropContext, mode: str, names: list[tuple[str, str]]) -> HrefResponse:
    stats = evaluate_props(names if mode == "prop" else None, ctx, mode=mode)
    return HrefResponse(href=ctx.href, propstats=stats)


def _context(
    *,
    kind: ResourceKind,
    href: str,
    principal: Any,
    runtime: RuntimeSettings,
    dav_root: str,
    collection: Any | None = None,
) -> PropContext:
    return PropContext(
        kind=kind,
        href=href,
        principal=principal,
        dav_root=dav_root,
        max_resource_size=runtime.dav.max_resource_size,
        default_calendar_color=runtime.collections.default_calendar_color,
        collection=collection,
    )


async def _parse_propfind(request: Request) -> tuple[str, str, list[tuple[str, str]]]:
    depth = parse_depth(request.headers.get("depth"), default="0")
    xml_root = await parse_xml_body(request)
    mode, names = requested_prop_names(xml_root)
    return depth, mode, names


async def propfind_root(request: Request, session: Any, user: Any) -> Response:
    depth, mode, names = await _parse_propfind(request)
    runtime = await current_runtime(session)
    principal = principal_view(user)
    root = dav_root_of(request)

    responses = [
        _eval_one(
            _context(
                kind=ResourceKind.ROOT,
                href=f"{root}/",
                principal=principal,
                runtime=runtime,
                dav_root=root,
            ),
            mode,
            names,
        )
    ]
    if depth == "1":
        responses.append(
            _eval_one(
                _context(
                    kind=ResourceKind.PRINCIPAL,
                    href=principal_path(user.username, root=root),
                    principal=principal,
                    runtime=runtime,
                    dav_root=root,
                ),
                mode,
                names,
            )
        )
    return multistatus_response(responses)


async def propfind_principal(request: Request, session: Any, user: Any, path_user: str) -> Response:
    _depth, mode, names = await _parse_propfind(request)
    runtime = await current_runtime(session)
    principal = principal_view(user)
    root = dav_root_of(request)
    ctx = _context(
        kind=ResourceKind.PRINCIPAL,
        href=principal_path(path_user, root=root),
        principal=principal,
        runtime=runtime,
        dav_root=root,
    )
    return multistatus_response([_eval_one(ctx, mode, names)])


async def propfind_home(request: Request, session: Any, user: Any, path_user: str) -> Response:
    depth, mode, names = await _parse_propfind(request)
    runtime = await current_runtime(session)
    principal = principal_view(user)
    root = dav_root_of(request)
    home_href = calendar_home_path(path_user, root=root)
    responses = [
        _eval_one(
            _context(
                kind=ResourceKind.HOME,
                href=home_href,
                principal=principal,
                runtime=runtime,
                dav_root=root,
            ),
            mode,
            names,
        )
    ]
    if depth == "1":
        calendars = await CollectionService().list_calendars(session, user.id)
        for col in calendars:
            href = collection_path(path_user, col.slug, root=root)
            coll_view = await dav_collection_view(request, session, user, col, href)
            ctx = _context(
                kind=ResourceKind.COLLECTION,
                href=href,
                principal=principal,
                runtime=runtime,
                dav_root=root,
                collection=coll_view,
            )
            ctx.overlay_rev = coll_view.overlay_rev
            ctx.show_original = coll_view.show_original
            responses.append(_eval_one(ctx, mode, names))
    return multistatus_response(responses)
