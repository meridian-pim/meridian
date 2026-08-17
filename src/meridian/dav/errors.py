"""Map domain exceptions to DAV HTTP status codes and error XML.

DAV responses are XML (or empty), never JSON. This module does not own
Multi-Status construction.
"""

from __future__ import annotations

from starlette.responses import Response

from meridian.core.errors import (
    AuthenticationError,
    ConflictError,
    InvalidPayloadError,
    InvalidSyncTokenError,
    MeridianError,
    NotFoundError,
    PermissionDeniedError,
    PreconditionFailedError,
    QuotaExceededError,
    RateLimitedError,
    ReadOnlyCollectionError,
    ResourceTooLargeError,
    UnsupportedComponentError,
)
from meridian.dav.webdav.depth import InfiniteDepthNotAllowed
from meridian.dav.webdav.xml import (
    NS_CALDAV,
    NS_CARDDAV,
    NS_DAV,
    NSMAP,
    element,
    subelement,
    tostring,
)

WWW_AUTHENTICATE = 'Basic realm="Meridian"'


class RequestBodyTooLarge(Exception):
    """HTTP request entity exceeds the DAV body cap (413)."""

    def __init__(self, *, size: int | None = None, limit: int) -> None:
        self.size = size
        self.limit = limit
        super().__init__("请求体超过大小上限")


class XmlResponse(Response):
    media_type = "application/xml; charset=utf-8"


def error_element(local: str, ns: str = NS_DAV) -> bytes:
    """``<?xml ...?><D:error xmlns:...><D:propfind-finite-depth/></D:error>``."""
    root = element(NS_DAV, "error", nsmap=NSMAP)
    subelement(root, ns, local)
    return tostring(root)


def dav_http_exception(
    status: int,
    *,
    error_local: str | None = None,
    error_ns: str = NS_DAV,
    headers: dict[str, str] | None = None,
    message: str | None = None,
) -> Response:
    """Build a DAV error response.

    If *error_local* is set, the body is a DAV ``error`` XML document with
    UTF-8 charset. Otherwise the body is empty (typical for 401 / 412 / 204).
    *message* is accepted for callers but is not serialized into the body.
    """
    hdrs = dict(headers) if headers is not None else None
    if error_local is None:
        return Response(status_code=status, headers=hdrs)
    return XmlResponse(
        content=error_element(error_local, error_ns), status_code=status, headers=hdrs
    )


def exception_to_response(exc: BaseException) -> Response:
    """Translate a domain / DAV exception into an HTTP response.

    Unknown ``MeridianError`` subclasses become 500. Non-Meridian exceptions
    are re-raised so Starlette can handle them.
    """
    if isinstance(exc, InfiniteDepthNotAllowed):
        return dav_http_exception(403, error_local="propfind-finite-depth")
    if isinstance(exc, RequestBodyTooLarge):
        return dav_http_exception(413)
    if isinstance(exc, PreconditionFailedError):
        return dav_http_exception(412)
    if isinstance(exc, InvalidPayloadError):
        return dav_http_exception(400)
    if isinstance(exc, UnsupportedComponentError):
        if exc.detail.get("collection_type") == "addressbook":
            return dav_http_exception(
                403, error_local="supported-address-data", error_ns=NS_CARDDAV
            )
        return dav_http_exception(403, error_local="supported-calendar-data", error_ns=NS_CALDAV)
    if isinstance(exc, ResourceTooLargeError):
        return dav_http_exception(507)
    if isinstance(exc, QuotaExceededError):
        return dav_http_exception(507)
    if isinstance(exc, ReadOnlyCollectionError):
        return dav_http_exception(403)
    if isinstance(exc, NotFoundError):
        return dav_http_exception(404)
    if isinstance(exc, ConflictError):
        return dav_http_exception(405)
    if isinstance(exc, AuthenticationError):
        return dav_http_exception(401, headers={"WWW-Authenticate": WWW_AUTHENTICATE})
    if isinstance(exc, RateLimitedError):
        return dav_http_exception(429)
    if isinstance(exc, PermissionDeniedError):
        return dav_http_exception(403)
    if isinstance(exc, InvalidSyncTokenError):
        return dav_http_exception(403, error_local="valid-sync-token")
    if isinstance(exc, MeridianError):
        return dav_http_exception(500)
    raise exc


def cannot_modify_protected_property() -> Response:
    """403 + ``DAV:cannot-modify-protected-property``."""
    return dav_http_exception(403, error_local="cannot-modify-protected-property")


def supported_report() -> Response:
    """403 + ``DAV:supported-report``."""
    return dav_http_exception(403, error_local="supported-report")


def supported_calendar_data() -> Response:
    """403 + ``C:supported-calendar-data``."""
    return dav_http_exception(403, error_local="supported-calendar-data", error_ns=NS_CALDAV)


def supported_address_data() -> Response:
    """403 + ``CARD:supported-address-data``."""
    return dav_http_exception(403, error_local="supported-address-data", error_ns=NS_CARDDAV)


def number_of_matches_within_limits() -> Response:
    """507 + ``CARD:number-of-matches-within-limits`` (RFC 6352 §8.6.2)."""
    return dav_http_exception(
        507, error_local="number-of-matches-within-limits", error_ns=NS_CARDDAV
    )
