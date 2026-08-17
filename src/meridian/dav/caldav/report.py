"""CalDAV REPORT: calendar-multiget / calendar-query (Phase 1.5)."""

from __future__ import annotations

from typing import Any

from starlette.requests import Request
from starlette.responses import Response


async def report_collection(
    request: Request, session: Any, user: Any, path_user: str, slug: str
) -> Response:
    raise NotImplementedError("C4: REPORT collection")
