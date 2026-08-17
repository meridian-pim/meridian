"""Compat DAV view: field-level merge on PUT, conservative projection on GET."""

from meridian.dav.compat.merge import merge_put
from meridian.dav.compat.profiles import match_profile
from meridian.dav.compat.projection import COMPAT_WRITABLE, project_calendar, project_vcard

__all__ = [
    "COMPAT_WRITABLE",
    "match_profile",
    "merge_put",
    "project_calendar",
    "project_vcard",
]
