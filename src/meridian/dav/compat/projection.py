"""Compat DAV output projection.

Wraps ``formats.ical.merge.compat_project``. Profile may strip or keep
``VTIMEZONE``; it must not drop ``VALARM`` (compat clients need alarms).
"""

from __future__ import annotations

from meridian.dav.compat.profiles import profile_spec
from meridian.formats.ical.merge import COMPAT_WRITABLE, compat_project
from meridian.formats.ical.parse import parse
from meridian.formats.ical.serialize import serialize
from meridian.formats.vcard.merge import compat_project as compat_project_vcard

__all__ = ["COMPAT_WRITABLE", "project_calendar", "project_vcard"]


def project_calendar(raw: str | bytes, profile: str) -> str:
    projected = compat_project(raw)
    if not profile_spec(profile).inline_vtimezone:
        parsed = parse(projected)
        parsed.tree.components = [
            child for child in parsed.tree.components if child.name != "VTIMEZONE"
        ]
        projected = serialize(parsed.tree)
    return projected.decode("utf-8")


def project_vcard(raw: str | bytes, profile: str) -> str:
    del profile
    return compat_project_vcard(raw).decode("utf-8")
