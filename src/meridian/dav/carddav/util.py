"""Shared CardDAV adapter helpers (this package only)."""

from __future__ import annotations

from typing import Any

from starlette.requests import Request

from meridian.dav.compat.profiles import match_profile
from meridian.dav.deps import dav_compat_of
from meridian.dav.webdav.multistatus import HrefResponse
from meridian.dav.webdav.props import PropContext, evaluate_props
from meridian.domain.resources.schemas import WriteMeta

HOME = "addressbooks"


def eval_one(ctx: PropContext, mode: str, names: list[tuple[str, str]]) -> HrefResponse:
    stats = evaluate_props(names if mode == "prop" else None, ctx, mode=mode)
    return HrefResponse(href=ctx.href, propstats=stats)


def write_meta(request: Request, user: Any) -> WriteMeta:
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


def compat_project_vcard(request: Request, raw: str | None) -> str | None:
    """Compat projection when ``project_vcard`` exists; otherwise None (use raw)."""
    if raw is None or not dav_compat_of(request):
        return None
    try:
        from meridian.dav.compat import projection as compat_projection

        project = getattr(compat_projection, "project_vcard", None)
        if project is None:
            return None
        projected = project(raw, match_profile(request.headers.get("user-agent")))
    except (ImportError, AttributeError):
        return None
    if isinstance(projected, str):
        return projected
    return None if projected is None else str(projected)
