"""DAV href helpers. Collection URLs end with ``/``; resource URLs do not."""

from __future__ import annotations

DAV_ROOT = "/dav"
COMPAT_ROOT = "/compat"


def principal_path(username: str, *, root: str = DAV_ROOT) -> str:
    return f"{root}/principals/{username}/"


def calendar_home_path(username: str, *, root: str = DAV_ROOT) -> str:
    return f"{root}/calendars/{username}/"


def addressbook_home_path(username: str, *, root: str = DAV_ROOT) -> str:
    return f"{root}/addressbooks/{username}/"


def collection_path(
    username: str,
    slug: str,
    *,
    home: str = "calendars",
    root: str = DAV_ROOT,
) -> str:
    return f"{root}/{home}/{username}/{slug}/"


def resource_path(
    username: str,
    slug: str,
    href: str,
    *,
    home: str = "calendars",
    root: str = DAV_ROOT,
) -> str:
    return f"{root}/{home}/{username}/{slug}/{href}"
