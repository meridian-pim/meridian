"""从用户提供的 URL 发现远端 CalDAV 日历。

本模块是 L1 适配层：可以使用 httpx，禁止 import ``meridian.db`` 或 SQLAlchemy。
容错缺失的 ``/.well-known/caldav``，以及 URL 已指向日历 collection 的情况。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import httpx

from meridian.dav.webdav.xml import NS_CALDAV, NS_CS, NS_DAV
from meridian.sync.client import (
    CalDavClient,
    DavAuthError,
    DavClientError,
    build_propfind,
)
from meridian.sync.multistatus import MsResponse, MultiStatus, PropValue

__all__ = ["RemoteCalendar", "discover_calendars"]

_WELL_KNOWN_PROPS: tuple[tuple[str, str], ...] = (
    (NS_DAV, "current-user-principal"),
    (NS_DAV, "resourcetype"),
)
_DISCOVERY_PROPS: tuple[tuple[str, str], ...] = (
    (NS_DAV, "current-user-principal"),
    (NS_DAV, "resourcetype"),
    (NS_CALDAV, "calendar-home-set"),
    (NS_DAV, "displayname"),
    (NS_CS, "getctag"),
    (NS_DAV, "sync-token"),
    (NS_CALDAV, "supported-calendar-component-set"),
    (NS_DAV, "supported-report-set"),
)
_HOME_PROPS: tuple[tuple[str, str], ...] = (
    (NS_CALDAV, "calendar-home-set"),
    (NS_DAV, "resourcetype"),
)
_COMPONENT_NAMES: tuple[str, ...] = ("VEVENT", "VTODO", "VJOURNAL", "VFREEBUSY")
_DEFAULT_COMPONENTS: tuple[str, ...] = ("VEVENT", "VTODO")
_DISCOVERY_FAILED = "无法发现远端日历"


@dataclass(frozen=True, slots=True)
class RemoteCalendar:
    """远端 CalDAV 日历 collection。"""

    href: str
    display_name: str | None
    ctag: str | None
    sync_token: str | None
    supports_sync_collection: bool
    components: tuple[str, ...]


async def discover_calendars(client: CalDavClient, start_url: str) -> tuple[RemoteCalendar, ...]:
    """按 well-known → principal → calendar-home-set 发现日历。

    每一步都可能 404；``DavAuthError``（401）一律向上抛出。
    """

    start = _resolve_url(client, start_url)
    last_error: DavClientError | None = None
    saw_ok = False

    async def probe(
        url: str,
        *,
        depth: int,
        props: Sequence[tuple[str, str]],
    ) -> MultiStatus | None:
        nonlocal last_error, saw_ok
        try:
            parsed = await client.propfind(url, depth=depth, body=build_propfind(props))
        except DavAuthError:
            raise
        except DavClientError as exc:
            last_error = exc
            return None
        saw_ok = True
        return parsed

    current = start
    origin = _origin(start)
    if origin is not None:
        well_known = f"{origin}/.well-known/caldav"
        well_known_ms = await probe(well_known, depth=0, props=_WELL_KNOWN_PROPS)
        if well_known_ms is not None:
            current = _current_from_multistatus(well_known_ms, well_known) or current

    current_ms = await probe(current, depth=0, props=_DISCOVERY_PROPS)
    if current_ms is not None:
        current_resp = _primary_response(current_ms, current)
        if current_resp is not None and _is_calendar(current_resp):
            return (_to_remote_calendar(current_resp, current),)

        home: str | None = None
        if current_resp is not None:
            home = _href_prop(current_resp, NS_CALDAV, "calendar-home-set", current)
            principal = _href_prop(current_resp, NS_DAV, "current-user-principal", current)
            if principal is not None:
                principal_ms = await probe(principal, depth=0, props=_HOME_PROPS)
                if principal_ms is not None:
                    principal_resp = _primary_response(principal_ms, principal)
                    if principal_resp is not None:
                        home = (
                            _href_prop(principal_resp, NS_CALDAV, "calendar-home-set", principal)
                            or home
                        )

        if home is not None:
            home_ms = await probe(home, depth=1, props=_DISCOVERY_PROPS)
            if home_ms is not None:
                found = _calendars_in(home_ms, home)
                if found:
                    return found

    fallback_ms = await probe(start, depth=1, props=_DISCOVERY_PROPS)
    if fallback_ms is not None:
        found = _calendars_in(fallback_ms, start)
        if found:
            return found

    if last_error is not None and not saw_ok:
        raise last_error
    raise DavClientError(_DISCOVERY_FAILED)


def _resolve_url(client: CalDavClient, url: str) -> str:
    candidate = url.strip()
    parsed = httpx.URL(candidate)
    if parsed.scheme in {"http", "https"} and parsed.host:
        return str(_strip_userinfo(parsed))
    base = httpx.URL(client._base_url)
    return str(_strip_userinfo(base.join(candidate)))


def _origin(url: str) -> str | None:
    parsed = httpx.URL(url)
    host = parsed.host
    if not parsed.scheme or not host:
        return None
    port = parsed.port
    if port is None:
        return f"{parsed.scheme}://{host}"
    return f"{parsed.scheme}://{host}:{port}"


def _strip_userinfo(url: httpx.URL) -> httpx.URL:
    if not url.username and not url.password:
        return url
    return url.copy_with(username=None, password=None)


def _absolute_href(base: str, href: str) -> str:
    joined = _strip_userinfo(httpx.URL(base).join(href.strip()))
    return str(joined)


def _norm_path(path: str) -> str:
    if not path:
        return "/"
    collapsed = path.rstrip("/")
    return collapsed or "/"


def _same_resource(left: str, right: str) -> bool:
    a = httpx.URL(left)
    b = httpx.URL(right)
    if (a.host or "").lower() != (b.host or "").lower():
        return False
    if (a.scheme or "") != (b.scheme or ""):
        return False
    return _norm_path(a.path) == _norm_path(b.path)


def _current_from_multistatus(parsed: MultiStatus, request_url: str) -> str | None:
    resp = _primary_response(parsed, request_url)
    if resp is None or not resp.href.strip():
        return None
    return _absolute_href(request_url, resp.href)


def _primary_response(parsed: MultiStatus, request_url: str) -> MsResponse | None:
    if not parsed.responses:
        return None
    for resp in parsed.responses:
        if resp.href and _same_resource(request_url, _absolute_href(request_url, resp.href)):
            return resp
    return parsed.responses[0]


def _is_calendar(resp: MsResponse) -> bool:
    if resp.is_calendar:
        return True
    resourcetype = _find_prop(resp, NS_DAV, "resourcetype")
    return resourcetype is not None and "calendar" in resourcetype.element_localnames


def _find_prop(resp: MsResponse, namespace: str, name: str) -> PropValue | None:
    for prop in resp.props:
        if prop.namespace == namespace and prop.name == name:
            return prop
    return None


def _prop_text(resp: MsResponse, namespace: str, name: str) -> str | None:
    prop = _find_prop(resp, namespace, name)
    if prop is None or prop.text is None:
        return None
    text = prop.text.strip()
    return text or None


def _href_from_text(text: str | None) -> str | None:
    """从属性文本中取出 href。``PropValue.text`` 一般为子元素拼接文本。"""

    if text is None:
        return None
    for token in text.split():
        candidate = token.strip()
        if candidate.startswith(("http://", "https://", "/")):
            return candidate
    stripped = text.strip()
    return stripped or None


def _href_from_prop(prop: PropValue) -> str | None:
    href = _href_from_text(prop.text)
    if href is not None:
        return href
    # 仅有 DAV:href 子元素、无拼接文本时无法还原路径（PropValue 不保留子树）。
    return None


def _href_prop(resp: MsResponse, namespace: str, name: str, request_url: str) -> str | None:
    prop = _find_prop(resp, namespace, name)
    if prop is None:
        return None
    raw = _href_from_prop(prop)
    if raw is None:
        return None
    return _absolute_href(request_url, raw)


def _supports_sync_collection(resp: MsResponse) -> bool:
    if _prop_text(resp, NS_DAV, "sync-token"):
        return True
    report_set = _find_prop(resp, NS_DAV, "supported-report-set")
    if report_set is None:
        return False
    if "sync-collection" in report_set.element_localnames:
        return True
    return bool(report_set.text and "sync-collection" in report_set.text)


def _components_from_text(text: str | None) -> tuple[str, ...]:
    if not text:
        return ()
    upper = text.upper()
    return tuple(name for name in _COMPONENT_NAMES if name in upper)


def _components_of(resp: MsResponse, *, is_calendar: bool) -> tuple[str, ...]:
    prop = _find_prop(resp, NS_CALDAV, "supported-calendar-component-set")
    if prop is not None:
        found = _components_from_text(prop.text)
        if found:
            return found
    if is_calendar:
        return _DEFAULT_COMPONENTS
    return ()


def _to_remote_calendar(resp: MsResponse, request_url: str) -> RemoteCalendar:
    href = _absolute_href(request_url, resp.href) if resp.href.strip() else request_url
    return RemoteCalendar(
        href=href,
        display_name=resp.displayname,
        ctag=resp.ctag,
        sync_token=_prop_text(resp, NS_DAV, "sync-token"),
        supports_sync_collection=_supports_sync_collection(resp),
        components=_components_of(resp, is_calendar=_is_calendar(resp)),
    )


def _calendars_in(parsed: MultiStatus, request_url: str) -> tuple[RemoteCalendar, ...]:
    found: list[RemoteCalendar] = []
    for resp in parsed.responses:
        if resp.is_deleted:
            continue
        if resp.status >= 400:
            continue
        if not _is_calendar(resp):
            continue
        found.append(_to_remote_calendar(resp, request_url))
    return tuple(found)
