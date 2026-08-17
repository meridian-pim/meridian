"""Depth header parsing for WebDAV PROPFIND / COPY / MOVE."""

from __future__ import annotations

from typing import Literal

from meridian.core.errors import InvalidPayloadError


class InfiniteDepthNotAllowed(Exception):
    """Depth: infinity is rejected. Adapter maps this to 403 + DAV:propfind-finite-depth."""


def parse_depth(header: str | None, *, default: str = "0") -> Literal["0", "1"]:
    """Accept '0', '1', case-insensitive 'infinity'.

    Missing header → default.
    Strip whitespace.
    infinity (any case) → raise InfiniteDepthNotAllowed.
    Anything else → meridian.core.errors.InvalidPayloadError.
    """
    raw = default if header is None else header
    value = raw.strip()
    if value.lower() == "infinity":
        raise InfiniteDepthNotAllowed("Depth: infinity 不被允许")
    if value == "0":
        return "0"
    if value == "1":
        return "1"
    raise InvalidPayloadError("非法的 Depth 头", depth=value)
