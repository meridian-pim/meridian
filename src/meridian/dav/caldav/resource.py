"""Calendar resource GET / HEAD / PUT / DELETE / PROPFIND (Phase 1.4)."""

from __future__ import annotations

from typing import Any

from starlette.requests import Request
from starlette.responses import Response


async def get_resource(
    request: Request, session: Any, user: Any, path_user: str, slug: str, href: str
) -> Response:
    raise NotImplementedError("C3: GET resource")


async def head_resource(
    request: Request, session: Any, user: Any, path_user: str, slug: str, href: str
) -> Response:
    raise NotImplementedError("C3: HEAD resource")


async def put_resource(
    request: Request, session: Any, user: Any, path_user: str, slug: str, href: str
) -> Response:
    raise NotImplementedError("C3: PUT resource")


async def delete_resource(
    request: Request, session: Any, user: Any, path_user: str, slug: str, href: str
) -> Response:
    raise NotImplementedError("C3: DELETE resource")


async def propfind_resource(
    request: Request, session: Any, user: Any, path_user: str, slug: str, href: str
) -> Response:
    raise NotImplementedError("C3: PROPFIND resource")
