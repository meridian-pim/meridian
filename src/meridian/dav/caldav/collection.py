"""Calendar collection PROPFIND / PROPPATCH / MKCALENDAR / DELETE (Phase 1.3)."""

from __future__ import annotations

from typing import Any

from starlette.requests import Request
from starlette.responses import Response


async def propfind_collection(
    request: Request, session: Any, user: Any, path_user: str, slug: str
) -> Response:
    raise NotImplementedError("C2: PROPFIND collection")


async def proppatch_collection(
    request: Request, session: Any, user: Any, path_user: str, slug: str
) -> Response:
    raise NotImplementedError("C2: PROPPATCH collection")


async def mkcalendar(
    request: Request, session: Any, user: Any, path_user: str, slug: str
) -> Response:
    raise NotImplementedError("C2: MKCALENDAR")


async def delete_collection(
    request: Request, session: Any, user: Any, path_user: str, slug: str
) -> Response:
    raise NotImplementedError("C2: DELETE collection")
