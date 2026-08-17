"""CalDAV service discovery (Phase 1.2).

Handlers for ``/dav/``, ``/dav/principals/{user}/``, ``/dav/calendars/{user}/``.
"""

from __future__ import annotations

from typing import Any

from starlette.requests import Request
from starlette.responses import Response


async def propfind_root(request: Request, session: Any, user: Any) -> Response:
    raise NotImplementedError("C1: PROPFIND /dav/")


async def propfind_principal(request: Request, session: Any, user: Any, path_user: str) -> Response:
    raise NotImplementedError("C1: PROPFIND /dav/principals/{user}/")


async def propfind_home(request: Request, session: Any, user: Any, path_user: str) -> Response:
    raise NotImplementedError("C1: PROPFIND /dav/calendars/{user}/")
