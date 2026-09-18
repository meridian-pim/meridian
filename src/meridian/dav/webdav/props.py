"""WebDAV / CalDAV 属性注册表。

L1 适配层：可以调用 domain，禁止 import ``meridian.db`` 或 SQLAlchemy。
取值函数只读 DTO，由上层 handler 从 ORM 填入。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import format_datetime
from enum import StrEnum

from lxml import etree

from meridian.core.errors import InvalidPayloadError
from meridian.dav.webdav.multistatus import Propstat, merge_propstats
from meridian.dav.webdav.xml import (
    DAV_ALLPROP,
    DAV_PROP,
    DAV_PROPFIND,
    DAV_PROPNAME,
    NS_CALDAV,
    NS_CARDDAV,
    NS_CS,
    NS_DAV,
    NS_ICAL,
    element,
    localname,
    namespace,
    subelement,
)
from meridian.domain.sync_journal.service import SyncJournalService

_FULL_PRIVILEGES: tuple[str, ...] = (
    "read",
    "write",
    "write-properties",
    "write-content",
    "bind",
    "unbind",
)
_GENERATED_PRIVILEGES: tuple[str, ...] = (
    "read",
    "write-properties",
)
_READ_PRIVILEGES: tuple[str, ...] = ("read",)


class ResourceKind(StrEnum):
    ROOT = "root"
    PRINCIPAL = "principal"
    HOME = "home"  # /dav/calendars/{user}/ or /dav/addressbooks/{user}/
    COLLECTION = "collection"
    RESOURCE = "resource"


@dataclass
class PrincipalView:
    username: str
    display_name: str
    email: str | None = None


@dataclass
class CollectionView:
    id: int
    slug: str
    name: str
    description: str | None
    color: str | None
    display_order: int
    source_type: str  # local | external | generated
    supported_components: list[str]
    sync_seq: int
    collection_type: str  # calendar | addressbook
    href: str  # e.g. /dav/calendars/loong/calendar/
    calendar_timezone: str | None = None
    overlay_rev: int = 0
    show_original: bool = False


@dataclass
class ResourceView:
    href: str  # filename inside collection, e.g. abc.ics
    etag: str  # already quoted
    content_type: str
    size_bytes: int
    component_type: str  # VEVENT | VTODO | ...
    updated_at: datetime  # aware
    raw_data: str | None = None  # only needed for calendar-data / address-data
    calendar_data: str | None = None  # Compat projection; Full DAV leaves this unset
    address_data: str | None = None


@dataclass
class PropContext:
    kind: ResourceKind
    href: str  # this resource's absolute path, collections end with /
    principal: PrincipalView
    dav_root: str = "/dav"  # no trailing slash
    collection: CollectionView | None = None
    resource: ResourceView | None = None
    max_resource_size: int = 10 * 1024 * 1024  # 与 dav.max_resource_size 描述符默认值相同
    default_calendar_color: str = "#3178C6"  # 对应 collections.default_calendar_color
    extra_collections: list[CollectionView] | None = None
    overlay_rev: int = 0
    show_original: bool = False


@dataclass(frozen=True)
class PropSpec:
    ns: str
    name: str
    kinds: frozenset[ResourceKind]
    writable: bool
    include_in_allprop: bool
    getter: Callable[[PropContext], etree._Element | None]


_REGISTRY: list[PropSpec] = []


def prop_key(ns: str, name: str) -> tuple[str, str]:
    return (ns, name)


def get_spec(ns: str, name: str) -> PropSpec | None:
    """Lookup by (ns, localname). name match is case-sensitive per XML; DAV properties are lowercase."""
    key = prop_key(ns, name)
    for spec in _REGISTRY:
        if (spec.ns, spec.name) == key:
            return spec
    return None


def specs_for(kind: ResourceKind, *, allprop: bool = False) -> list[PropSpec]:
    """All specs applicable to kind; if allprop, skip include_in_allprop=False."""
    matched = [spec for spec in _REGISTRY if kind in spec.kinds]
    if allprop:
        return [spec for spec in matched if spec.include_in_allprop]
    return matched


def is_writable(ns: str, name: str) -> bool:
    spec = get_spec(ns, name)
    return spec is not None and spec.writable


def requested_prop_names(propfind_root: etree._Element | None) -> tuple[str, list[tuple[str, str]]]:
    """Parse <D:propfind>.

    Returns (mode, names) where mode in {"prop", "allprop", "propname"}.
    None root or <allprop> → ("allprop", []).
    <propname> → ("propname", []).
    <prop> children → ("prop", [(ns, local), ...]) preserving order, skip non-element nodes.
    Unknown structure → meridian.core.errors.InvalidPayloadError.
    """
    if propfind_root is None:
        return ("allprop", [])
    if propfind_root.tag == DAV_ALLPROP:
        return ("allprop", [])
    if propfind_root.tag != DAV_PROPFIND:
        raise InvalidPayloadError("PROPFIND 体必须是 DAV:propfind")
    modes = _element_children(propfind_root)
    if len(modes) != 1:
        raise InvalidPayloadError("PROPFIND 体结构无效")
    child = modes[0]
    if child.tag == DAV_ALLPROP:
        return ("allprop", [])
    if child.tag == DAV_PROPNAME:
        return ("propname", [])
    if child.tag == DAV_PROP:
        names = [(namespace(el), localname(el)) for el in _element_children(child)]
        return ("prop", names)
    raise InvalidPayloadError("PROPFIND 体结构无效")


def evaluate_props(
    names: Sequence[tuple[str, str]] | None,
    ctx: PropContext,
    *,
    mode: str = "prop",
) -> list[Propstat]:
    """Evaluate live properties into 200 / 404 Propstat groups.

    mode=prop: evaluate each requested (ns,name). Unknown or getter None → 404
    propstat with empty element {ns}name.
    mode=allprop: evaluate specs_for(kind, allprop=True).
    mode=propname: every spec for the kind (including include_in_allprop=False),
    as empty elements.
    Never raise on unknown live properties — 404 propstat.
    """
    if mode == "allprop":
        found: list[etree._Element] = []
        for live in specs_for(ctx.kind, allprop=True):
            el = live.getter(ctx)
            if el is not None:
                found.append(el)
        if not found:
            return []
        return [Propstat(status=200, props=found)]
    if mode == "propname":
        empty = [empty_prop(live.ns, live.name) for live in specs_for(ctx.kind, allprop=False)]
        if not empty:
            return []
        return [Propstat(status=200, props=empty)]
    if mode != "prop":
        raise InvalidPayloadError("未知的 PROPFIND 模式")
    items: list[Propstat] = []
    for ns, name in names or ():
        requested = get_spec(ns, name)
        if requested is None or ctx.kind not in requested.kinds:
            items.append(Propstat(status=404, props=[empty_prop(ns, name)]))
            continue
        el = requested.getter(ctx)
        if el is None:
            items.append(Propstat(status=404, props=[empty_prop(ns, name)]))
        else:
            items.append(Propstat(status=200, props=[el]))
    return merge_propstats(items)


def empty_prop(ns: str, name: str) -> etree._Element:
    return element(ns, name)


def _element_children(parent: etree._Element) -> list[etree._Element]:
    return [child for child in parent if isinstance(child.tag, str)]


def _principal_href(ctx: PropContext) -> str:
    return f"{ctx.dav_root}/principals/{ctx.principal.username}/"


def _calendar_home_href(ctx: PropContext) -> str:
    return f"{ctx.dav_root}/calendars/{ctx.principal.username}/"


def _addressbook_home_href(ctx: PropContext) -> str:
    return f"{ctx.dav_root}/addressbooks/{ctx.principal.username}/"


def _wrap_href(ns: str, name: str, href: str) -> etree._Element:
    el = element(ns, name)
    subelement(el, NS_DAV, "href", href)
    return el


def _calendar_collection(ctx: PropContext) -> CollectionView | None:
    if ctx.collection is None or ctx.collection.collection_type != "calendar":
        return None
    return ctx.collection


def _addressbook_collection(ctx: PropContext) -> CollectionView | None:
    if ctx.collection is None or ctx.collection.collection_type != "addressbook":
        return None
    return ctx.collection


def _allows_write(ctx: PropContext) -> bool:
    return ctx.collection is None or ctx.collection.source_type == "local"


def _overlay_view(ctx: PropContext) -> bool:
    """覆盖后视图凭据：只读日历对外报写，好让 Apple PUT 进 sidecar。"""
    if ctx.show_original:
        return False
    coll = ctx.collection
    if coll is None:
        return False
    if coll.show_original:
        return False
    return coll.collection_type == "calendar" and coll.source_type != "local"


def _privilege_names(ctx: PropContext) -> tuple[str, ...]:
    if _allows_write(ctx):
        return _FULL_PRIVILEGES
    if _overlay_view(ctx):
        return _FULL_PRIVILEGES
    if ctx.collection is not None and ctx.collection.source_type == "generated":
        return _GENERATED_PRIVILEGES
    return _READ_PRIVILEGES


def _overlay_token_rev(ctx: PropContext) -> int | None:
    if not _overlay_view(ctx) or ctx.collection is None:
        return None
    if ctx.overlay_rev:
        return ctx.overlay_rev
    return ctx.collection.overlay_rev


def _privilege_set(names: Sequence[str]) -> etree._Element:
    el = element(NS_DAV, "current-user-privilege-set")
    for name in names:
        privilege = subelement(el, NS_DAV, "privilege")
        subelement(privilege, NS_DAV, name)
    return el


def _get_resourcetype(ctx: PropContext) -> etree._Element:
    el = element(NS_DAV, "resourcetype")
    if ctx.kind == ResourceKind.RESOURCE:
        return el
    subelement(el, NS_DAV, "collection")
    if ctx.kind == ResourceKind.PRINCIPAL:
        subelement(el, NS_DAV, "principal")
    elif ctx.kind == ResourceKind.COLLECTION and ctx.collection is not None:
        ctype = ctx.collection.collection_type
        if ctype == "calendar":
            subelement(el, NS_CALDAV, "calendar")
        elif ctype == "addressbook":
            subelement(el, NS_CARDDAV, "addressbook")
    return el


def _get_displayname(ctx: PropContext) -> etree._Element | None:
    if ctx.kind == ResourceKind.ROOT:
        return element(NS_DAV, "displayname", "Meridian")
    if ctx.kind in (ResourceKind.PRINCIPAL, ResourceKind.HOME):
        return element(NS_DAV, "displayname", ctx.principal.display_name)
    if ctx.kind == ResourceKind.COLLECTION and ctx.collection is not None:
        return element(NS_DAV, "displayname", ctx.collection.name)
    return None


def _get_current_user_principal(ctx: PropContext) -> etree._Element:
    return _wrap_href(NS_DAV, "current-user-principal", _principal_href(ctx))


def _get_principal_url(ctx: PropContext) -> etree._Element:
    return _wrap_href(NS_DAV, "principal-URL", _principal_href(ctx))


def _get_owner(ctx: PropContext) -> etree._Element:
    return _wrap_href(NS_DAV, "owner", _principal_href(ctx))


def _get_current_user_privilege_set(ctx: PropContext) -> etree._Element:
    return _privilege_set(_privilege_names(ctx))


def _get_getetag(ctx: PropContext) -> etree._Element | None:
    if ctx.resource is None:
        return None
    return element(NS_DAV, "getetag", ctx.resource.etag)


def _get_getcontenttype(ctx: PropContext) -> etree._Element | None:
    if ctx.resource is None:
        return None
    stored = ctx.resource.content_type.lower()
    if "vcard" in stored or ctx.resource.component_type == "VCARD":
        value = "text/vcard; charset=utf-8"
    else:
        value = f"text/calendar; charset=utf-8; component={ctx.resource.component_type}"
    return element(NS_DAV, "getcontenttype", value)


def _get_getcontentlength(ctx: PropContext) -> etree._Element | None:
    if ctx.resource is None:
        return None
    return element(NS_DAV, "getcontentlength", str(ctx.resource.size_bytes))


def _get_getlastmodified(ctx: PropContext) -> etree._Element | None:
    if ctx.resource is None:
        return None
    http_date = format_datetime(ctx.resource.updated_at.astimezone(UTC), usegmt=True)
    return element(NS_DAV, "getlastmodified", http_date)


def _get_supported_report_set(ctx: PropContext) -> etree._Element:
    el = element(NS_DAV, "supported-report-set")
    if ctx.kind != ResourceKind.COLLECTION:
        return el
    if _calendar_collection(ctx) is not None:
        for report_name in ("calendar-query", "calendar-multiget"):
            supported = subelement(el, NS_DAV, "supported-report")
            report = subelement(supported, NS_DAV, "report")
            subelement(report, NS_CALDAV, report_name)
        supported = subelement(el, NS_DAV, "supported-report")
        report = subelement(supported, NS_DAV, "report")
        subelement(report, NS_DAV, "sync-collection")
    elif _addressbook_collection(ctx) is not None:
        for report_name in ("addressbook-query", "addressbook-multiget"):
            supported = subelement(el, NS_DAV, "supported-report")
            report = subelement(supported, NS_DAV, "report")
            subelement(report, NS_CARDDAV, report_name)
        supported = subelement(el, NS_DAV, "supported-report")
        report = subelement(supported, NS_DAV, "report")
        subelement(report, NS_DAV, "sync-collection")
    return el


def _get_sync_token(ctx: PropContext) -> etree._Element | None:
    if ctx.collection is None:
        return None
    overlay_rev = _overlay_token_rev(ctx)
    token = SyncJournalService().encode(
        ctx.collection.id, ctx.collection.sync_seq, overlay_rev=overlay_rev
    )
    return element(NS_DAV, "sync-token", token)


def _get_calendar_home_set(ctx: PropContext) -> etree._Element:
    return _wrap_href(NS_CALDAV, "calendar-home-set", _calendar_home_href(ctx))


def _get_calendar_user_address_set(ctx: PropContext) -> etree._Element:
    el = element(NS_CALDAV, "calendar-user-address-set")
    subelement(el, NS_DAV, "href", _principal_href(ctx))
    if ctx.principal.email is not None:
        subelement(el, NS_DAV, "href", f"mailto:{ctx.principal.email}")
    return el


def _get_calendar_description(ctx: PropContext) -> etree._Element | None:
    coll = _calendar_collection(ctx)
    if coll is None:
        return None
    return element(NS_CALDAV, "calendar-description", coll.description)


def _get_supported_calendar_component_set(ctx: PropContext) -> etree._Element | None:
    coll = _calendar_collection(ctx)
    if coll is None:
        return None
    el = element(NS_CALDAV, "supported-calendar-component-set")
    for component in coll.supported_components:
        subelement(el, NS_CALDAV, "comp").set("name", component)
    return el


def _get_supported_calendar_data(ctx: PropContext) -> etree._Element | None:
    if _calendar_collection(ctx) is None:
        return None
    el = element(NS_CALDAV, "supported-calendar-data")
    calendar_data = subelement(el, NS_CALDAV, "calendar-data")
    calendar_data.set("content-type", "text/calendar")
    calendar_data.set("version", "2.0")
    return el


def _get_max_resource_size(ctx: PropContext) -> etree._Element | None:
    if _calendar_collection(ctx) is None:
        return None
    return element(NS_CALDAV, "max-resource-size", str(ctx.max_resource_size))


def _get_calendar_data(ctx: PropContext) -> etree._Element | None:
    if ctx.resource is None or _calendar_collection(ctx) is None:
        return None
    data = ctx.resource.calendar_data
    if data is None:
        data = ctx.resource.raw_data
    if data is None:
        return None
    return element(NS_CALDAV, "calendar-data", data)


def _get_calendar_timezone(ctx: PropContext) -> etree._Element | None:
    coll = _calendar_collection(ctx)
    if coll is None or coll.calendar_timezone is None:
        return None
    return element(NS_CALDAV, "calendar-timezone", coll.calendar_timezone)


def _get_addressbook_home_set(ctx: PropContext) -> etree._Element:
    return _wrap_href(NS_CARDDAV, "addressbook-home-set", _addressbook_home_href(ctx))


def _get_addressbook_description(ctx: PropContext) -> etree._Element | None:
    coll = _addressbook_collection(ctx)
    if coll is None:
        return None
    return element(NS_CARDDAV, "addressbook-description", coll.description)


def _get_supported_address_data(ctx: PropContext) -> etree._Element | None:
    if _addressbook_collection(ctx) is None:
        return None
    el = element(NS_CARDDAV, "supported-address-data")
    for version in ("3.0", "4.0"):
        address_data = subelement(el, NS_CARDDAV, "address-data")
        address_data.set("content-type", "text/vcard")
        address_data.set("version", version)
    return el


def _get_carddav_max_resource_size(ctx: PropContext) -> etree._Element | None:
    if _addressbook_collection(ctx) is None:
        return None
    return element(NS_CARDDAV, "max-resource-size", str(ctx.max_resource_size))


def _get_address_data(ctx: PropContext) -> etree._Element | None:
    if ctx.resource is None or _addressbook_collection(ctx) is None:
        return None
    data = ctx.resource.address_data
    if data is None:
        data = ctx.resource.raw_data
    if data is None:
        return None
    return element(NS_CARDDAV, "address-data", data)


def _get_calendar_color(ctx: PropContext) -> etree._Element | None:
    coll = _calendar_collection(ctx)
    if coll is None:
        return None
    color = coll.color if coll.color is not None else ctx.default_calendar_color
    return element(NS_ICAL, "calendar-color", color)


def _get_calendar_order(ctx: PropContext) -> etree._Element | None:
    coll = _calendar_collection(ctx)
    if coll is None:
        return None
    return element(NS_ICAL, "calendar-order", str(coll.display_order))


def _get_getctag(ctx: PropContext) -> etree._Element | None:
    if ctx.collection is None:
        return None
    overlay_rev = _overlay_token_rev(ctx)
    if overlay_rev is None:
        value = str(ctx.collection.sync_seq)
    else:
        value = f"{ctx.collection.sync_seq}.{overlay_rev}"
    return element(NS_CS, "getctag", value)


def _add(
    ns: str,
    name: str,
    kinds: frozenset[ResourceKind],
    getter: Callable[[PropContext], etree._Element | None],
    *,
    writable: bool = False,
    include_in_allprop: bool = True,
) -> None:
    _REGISTRY.append(
        PropSpec(
            ns=ns,
            name=name,
            kinds=kinds,
            writable=writable,
            include_in_allprop=include_in_allprop,
            getter=getter,
        )
    )


_ALL = frozenset(ResourceKind)
_ROOT_PRINCIPAL = frozenset({ResourceKind.ROOT, ResourceKind.PRINCIPAL})
_DISPLAYNAME_KINDS = frozenset(
    {ResourceKind.ROOT, ResourceKind.PRINCIPAL, ResourceKind.HOME, ResourceKind.COLLECTION}
)
_PRIVILEGE_KINDS = frozenset({ResourceKind.COLLECTION, ResourceKind.RESOURCE, ResourceKind.HOME})
_OWNER_KINDS = frozenset({ResourceKind.COLLECTION, ResourceKind.RESOURCE})
_REPORT_KINDS = frozenset({ResourceKind.COLLECTION, ResourceKind.PRINCIPAL, ResourceKind.HOME})
_COLLECTION = frozenset({ResourceKind.COLLECTION})
_RESOURCE = frozenset({ResourceKind.RESOURCE})
_PRINCIPAL = frozenset({ResourceKind.PRINCIPAL})

_add(NS_DAV, "resourcetype", _ALL, _get_resourcetype)
_add(NS_DAV, "displayname", _DISPLAYNAME_KINDS, _get_displayname, writable=True)
_add(NS_DAV, "current-user-principal", _ALL, _get_current_user_principal)
_add(NS_DAV, "principal-URL", _ROOT_PRINCIPAL, _get_principal_url)
_add(NS_DAV, "owner", _OWNER_KINDS, _get_owner)
_add(NS_DAV, "current-user-privilege-set", _PRIVILEGE_KINDS, _get_current_user_privilege_set)
_add(NS_DAV, "getetag", _RESOURCE, _get_getetag)
_add(NS_DAV, "getcontenttype", _RESOURCE, _get_getcontenttype)
_add(NS_DAV, "getcontentlength", _RESOURCE, _get_getcontentlength)
_add(NS_DAV, "getlastmodified", _RESOURCE, _get_getlastmodified)
_add(NS_DAV, "supported-report-set", _REPORT_KINDS, _get_supported_report_set)
_add(NS_DAV, "sync-token", _COLLECTION, _get_sync_token)
_add(NS_CALDAV, "calendar-home-set", _PRINCIPAL, _get_calendar_home_set)
_add(NS_CALDAV, "calendar-user-address-set", _PRINCIPAL, _get_calendar_user_address_set)
_add(NS_CALDAV, "calendar-description", _COLLECTION, _get_calendar_description, writable=True)
_add(NS_CALDAV, "calendar-timezone", _COLLECTION, _get_calendar_timezone, writable=True)
_add(
    NS_CALDAV,
    "supported-calendar-component-set",
    _COLLECTION,
    _get_supported_calendar_component_set,
)
_add(NS_CALDAV, "supported-calendar-data", _COLLECTION, _get_supported_calendar_data)
_add(NS_CALDAV, "max-resource-size", _COLLECTION, _get_max_resource_size)
_add(
    NS_CALDAV,
    "calendar-data",
    _RESOURCE,
    _get_calendar_data,
    include_in_allprop=False,
)
_add(NS_CARDDAV, "addressbook-home-set", _PRINCIPAL, _get_addressbook_home_set)
_add(
    NS_CARDDAV,
    "addressbook-description",
    _COLLECTION,
    _get_addressbook_description,
    writable=True,
)
_add(NS_CARDDAV, "supported-address-data", _COLLECTION, _get_supported_address_data)
_add(NS_CARDDAV, "max-resource-size", _COLLECTION, _get_carddav_max_resource_size)
_add(
    NS_CARDDAV,
    "address-data",
    _RESOURCE,
    _get_address_data,
    include_in_allprop=False,
)
_add(NS_ICAL, "calendar-color", _COLLECTION, _get_calendar_color, writable=True)
_add(NS_ICAL, "calendar-order", _COLLECTION, _get_calendar_order, writable=True)
_add(NS_CS, "getctag", _COLLECTION, _get_getctag)
