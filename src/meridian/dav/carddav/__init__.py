"""CardDAV addressbook handlers."""

from __future__ import annotations

from meridian.dav.carddav import collection, discovery, resource
from meridian.dav.carddav.collection import (
    delete_collection,
    mkcol,
    propfind_collection,
    proppatch_collection,
)
from meridian.dav.carddav.discovery import propfind_home
from meridian.dav.carddav.resource import (
    delete_resource,
    get_resource,
    head_resource,
    propfind_resource,
    put_resource,
)

__all__ = [
    "collection",
    "delete_collection",
    "delete_resource",
    "discovery",
    "get_resource",
    "head_resource",
    "mkcol",
    "propfind_collection",
    "propfind_home",
    "propfind_resource",
    "proppatch_collection",
    "put_resource",
    "resource",
]
