"""FastAPI helpers for WebDAV / CalDAV verbs.

This is an L1 adapter: FastAPI / Starlette are allowed. Do not import
``meridian.db`` or SQLAlchemy. Do not register real application routes here.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypeVar

from fastapi import APIRouter, Request
from lxml import etree

from meridian.dav.webdav.xml import parse_xml

F = TypeVar("F", bound=Callable[..., Any])

DAV_METHODS = ("PROPFIND", "PROPPATCH", "REPORT", "MKCALENDAR", "MKCOL", "COPY", "MOVE")
DAV_COMPLIANCE = "1, 2, 3, calendar-access, extended-mkcol"
WELL_KNOWN_METHODS = (
    "GET",
    "HEAD",
    "POST",
    "PUT",
    "DELETE",
    "OPTIONS",
    "PROPFIND",
    "PROPPATCH",
    "REPORT",
    "MKCALENDAR",
    "MKCOL",
    "COPY",
    "MOVE",
)


def dav_route(router: APIRouter, path: str, method: str, **kwargs: Any) -> Callable[[F], F]:
    """Decorator: router.api_route(path, methods=[method], include_in_schema=False).

    *method* is uppercase like ``PROPFIND``.
    """

    def decorator(endpoint: F) -> F:
        router.api_route(
            path,
            methods=[method],
            include_in_schema=False,
            **kwargs,
        )(endpoint)
        return endpoint

    return decorator


async def read_body(request: Request) -> bytes:
    """request.body()."""
    return await request.body()


async def parse_xml_body(request: Request) -> etree._Element | None:
    """Empty body or whitespace-only → None (PROPFIND empty = allprop).

    Otherwise parse_xml. Invalid XML → InvalidPayloadError.
    """
    data = await request.body()
    if not data.strip():
        return None
    return parse_xml(data)
