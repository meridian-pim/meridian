"""Shared PROPFIND evaluation for a single href (Depth: 0)."""

from __future__ import annotations

from starlette.requests import Request

from meridian.dav.methods import parse_xml_body
from meridian.dav.webdav.depth import parse_depth
from meridian.dav.webdav.multistatus import HrefResponse, XmlResponse, multistatus_response
from meridian.dav.webdav.props import PropContext, evaluate_props, requested_prop_names


async def propfind_self(request: Request, ctx: PropContext) -> XmlResponse:
    """Evaluate properties of *ctx* itself. Rejects ``Depth: infinity``.

    Handlers that need Depth: 1 should call ``parse_depth`` themselves, then
    ``parse_xml_body`` + ``requested_prop_names`` + ``evaluate_props`` per href.
    """
    parse_depth(request.headers.get("depth"), default="0")
    root = await parse_xml_body(request)
    mode, names = requested_prop_names(root)
    propstats = evaluate_props(names if mode == "prop" else None, ctx, mode=mode)
    return multistatus_response([HrefResponse(href=ctx.href, propstats=propstats)])
