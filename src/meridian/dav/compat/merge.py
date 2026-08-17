"""Compat DAV PUT merge wrapper.

Storage semantics live in ``formats.ical.merge.merge``; profile is forwarded
and ignored there on purpose (ADR 0003).
"""

from __future__ import annotations

from meridian.formats.ical.merge import merge


def merge_put(old: str | bytes, new: str | bytes, profile: str) -> bytes:
    return merge(old, new, profile)
