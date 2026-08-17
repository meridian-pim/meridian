"""CardDAV addressbook-home PROPFIND."""

from __future__ import annotations

from typing import Any

from starlette.requests import Request
from starlette.responses import Response

from meridian.dav.carddav.util import HOME, eval_one
from meridian.dav.deps import current_runtime, dav_root_of
from meridian.dav.methods import parse_xml_body
from meridian.dav.paths import addressbook_home_path, collection_path
from meridian.dav.views import collection_view, principal_view
from meridian.dav.webdav.depth import parse_depth
from meridian.dav.webdav.multistatus import multistatus_response
from meridian.dav.webdav.props import PropContext, ResourceKind, requested_prop_names
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import CollectionService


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


async def propfind_home(request: Request, session: Any, user: Any, path_user: str) -> Response:
    depth, mode, names = await _parse_propfind(request)
    runtime = await current_runtime(session)
    principal = principal_view(user)
    root = dav_root_of(request)
    home_href = addressbook_home_path(path_user, root=root)
    responses = [
        eval_one(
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
        addressbooks = await CollectionService().list_addressbooks(session, user.id)
        for col in addressbooks:
            href = collection_path(path_user, col.slug, home=HOME, root=root)
            responses.append(
                eval_one(
                    _context(
                        kind=ResourceKind.COLLECTION,
                        href=href,
                        principal=principal,
                        runtime=runtime,
                        dav_root=root,
                        collection=collection_view(col, href),
                    ),
                    mode,
                    names,
                )
            )
    return multistatus_response(responses)
