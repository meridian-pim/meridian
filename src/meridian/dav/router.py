"""DAV / CalDAV HTTP routes.

Well-known redirects and OPTIONS live here. PROPFIND / PUT / REPORT etc.
delegate to ``meridian.dav.caldav.*`` so those modules can be filled without
touching this file.

Path parameter is ``username`` (not ``user``) so it does not collide with the
authenticated-principal dependency.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from starlette.responses import RedirectResponse, Response

from meridian.dav.caldav import collection as cal_collection
from meridian.dav.caldav import discovery as cal_discovery
from meridian.dav.caldav import report as cal_report
from meridian.dav.caldav import resource as cal_resource
from meridian.dav.deps import DavSession, DavUser, assert_same_user
from meridian.dav.methods import DAV_COMPLIANCE, WELL_KNOWN_METHODS, dav_route

router = APIRouter()

_ALLOW_ROOT = "OPTIONS, PROPFIND"
_ALLOW_PRINCIPAL = "OPTIONS, PROPFIND"
_ALLOW_HOME = "OPTIONS, PROPFIND, MKCALENDAR"
_ALLOW_COLLECTION = "OPTIONS, PROPFIND, PROPPATCH, REPORT, MKCALENDAR, DELETE"
_ALLOW_RESOURCE = "OPTIONS, GET, HEAD, PUT, DELETE, PROPFIND"


def _options(allow: str) -> Response:
    return Response(
        status_code=200,
        headers={
            "DAV": DAV_COMPLIANCE,
            "Allow": allow,
        },
    )


def _slash_redirect(request: Request) -> RedirectResponse:
    return RedirectResponse(url=request.url.path + "/", status_code=301)


def _well_known(_request: Request) -> RedirectResponse:
    return RedirectResponse(url="/dav/", status_code=301)


router.add_api_route(
    "/.well-known/caldav",
    _well_known,
    methods=list(WELL_KNOWN_METHODS),
    include_in_schema=False,
)
router.add_api_route(
    "/.well-known/caldav/",
    _well_known,
    methods=list(WELL_KNOWN_METHODS),
    include_in_schema=False,
)
router.add_api_route(
    "/.well-known/carddav",
    _well_known,
    methods=list(WELL_KNOWN_METHODS),
    include_in_schema=False,
)
router.add_api_route(
    "/.well-known/carddav/",
    _well_known,
    methods=list(WELL_KNOWN_METHODS),
    include_in_schema=False,
)


@router.api_route("/dav", methods=["OPTIONS"], include_in_schema=False)
@router.api_route("/dav/", methods=["OPTIONS"], include_in_schema=False)
async def options_root() -> Response:
    return _options(_ALLOW_ROOT)


@dav_route(router, "/dav/", "PROPFIND")
async def propfind_root(request: Request, session: DavSession, user: DavUser) -> Response:
    return await cal_discovery.propfind_root(request, session, user)


@router.api_route("/dav/principals/{username}", methods=["OPTIONS"], include_in_schema=False)
async def options_principal_noslash(request: Request) -> RedirectResponse:
    return _slash_redirect(request)


@router.api_route("/dav/principals/{username}/", methods=["OPTIONS"], include_in_schema=False)
async def options_principal() -> Response:
    return _options(_ALLOW_PRINCIPAL)


@dav_route(router, "/dav/principals/{username}", "PROPFIND")
async def propfind_principal_noslash(request: Request) -> RedirectResponse:
    return _slash_redirect(request)


@dav_route(router, "/dav/principals/{username}/", "PROPFIND")
async def propfind_principal(
    request: Request, session: DavSession, user: DavUser, username: str
) -> Response:
    assert_same_user(username, user)
    return await cal_discovery.propfind_principal(request, session, user, username)


@router.api_route("/dav/calendars/{username}", methods=["OPTIONS"], include_in_schema=False)
async def options_home_noslash(request: Request) -> RedirectResponse:
    return _slash_redirect(request)


@router.api_route("/dav/calendars/{username}/", methods=["OPTIONS"], include_in_schema=False)
async def options_home() -> Response:
    return _options(_ALLOW_HOME)


@dav_route(router, "/dav/calendars/{username}", "PROPFIND")
async def propfind_home_noslash(request: Request) -> RedirectResponse:
    return _slash_redirect(request)


@dav_route(router, "/dav/calendars/{username}/", "PROPFIND")
async def propfind_home(
    request: Request, session: DavSession, user: DavUser, username: str
) -> Response:
    assert_same_user(username, user)
    return await cal_discovery.propfind_home(request, session, user, username)


@dav_route(router, "/dav/calendars/{username}/", "MKCALENDAR")
async def mkcalendar_on_home() -> Response:
    return Response(status_code=403)


@router.api_route("/dav/calendars/{username}/{slug}", methods=["OPTIONS"], include_in_schema=False)
async def options_collection_noslash(request: Request) -> RedirectResponse:
    return _slash_redirect(request)


@router.api_route("/dav/calendars/{username}/{slug}/", methods=["OPTIONS"], include_in_schema=False)
async def options_collection() -> Response:
    return _options(_ALLOW_COLLECTION)


@dav_route(router, "/dav/calendars/{username}/{slug}", "PROPFIND")
@dav_route(router, "/dav/calendars/{username}/{slug}", "PROPPATCH")
@dav_route(router, "/dav/calendars/{username}/{slug}", "REPORT")
@dav_route(router, "/dav/calendars/{username}/{slug}", "MKCALENDAR")
@dav_route(router, "/dav/calendars/{username}/{slug}", "DELETE")
async def collection_noslash(request: Request) -> RedirectResponse:
    return _slash_redirect(request)


@dav_route(router, "/dav/calendars/{username}/{slug}/", "PROPFIND")
async def propfind_collection(
    request: Request, session: DavSession, user: DavUser, username: str, slug: str
) -> Response:
    assert_same_user(username, user)
    return await cal_collection.propfind_collection(request, session, user, username, slug)


@dav_route(router, "/dav/calendars/{username}/{slug}/", "PROPPATCH")
async def proppatch_collection(
    request: Request, session: DavSession, user: DavUser, username: str, slug: str
) -> Response:
    assert_same_user(username, user)
    return await cal_collection.proppatch_collection(request, session, user, username, slug)


@dav_route(router, "/dav/calendars/{username}/{slug}/", "MKCALENDAR")
async def mkcalendar(
    request: Request, session: DavSession, user: DavUser, username: str, slug: str
) -> Response:
    assert_same_user(username, user)
    return await cal_collection.mkcalendar(request, session, user, username, slug)


@dav_route(router, "/dav/calendars/{username}/{slug}/", "DELETE")
async def delete_collection(
    request: Request, session: DavSession, user: DavUser, username: str, slug: str
) -> Response:
    assert_same_user(username, user)
    return await cal_collection.delete_collection(request, session, user, username, slug)


@dav_route(router, "/dav/calendars/{username}/{slug}/", "REPORT")
async def report_collection(
    request: Request, session: DavSession, user: DavUser, username: str, slug: str
) -> Response:
    assert_same_user(username, user)
    return await cal_report.report_collection(request, session, user, username, slug)


@router.api_route(
    "/dav/calendars/{username}/{slug}/{href}",
    methods=["OPTIONS"],
    include_in_schema=False,
)
async def options_resource() -> Response:
    return _options(_ALLOW_RESOURCE)


@router.api_route(
    "/dav/calendars/{username}/{slug}/{href}",
    methods=["GET"],
    include_in_schema=False,
)
async def get_resource(
    request: Request, session: DavSession, user: DavUser, username: str, slug: str, href: str
) -> Response:
    assert_same_user(username, user)
    return await cal_resource.get_resource(request, session, user, username, slug, href)


@router.api_route(
    "/dav/calendars/{username}/{slug}/{href}",
    methods=["HEAD"],
    include_in_schema=False,
)
async def head_resource(
    request: Request, session: DavSession, user: DavUser, username: str, slug: str, href: str
) -> Response:
    assert_same_user(username, user)
    return await cal_resource.head_resource(request, session, user, username, slug, href)


@router.api_route(
    "/dav/calendars/{username}/{slug}/{href}",
    methods=["PUT"],
    include_in_schema=False,
)
async def put_resource(
    request: Request, session: DavSession, user: DavUser, username: str, slug: str, href: str
) -> Response:
    assert_same_user(username, user)
    return await cal_resource.put_resource(request, session, user, username, slug, href)


@router.api_route(
    "/dav/calendars/{username}/{slug}/{href}",
    methods=["DELETE"],
    include_in_schema=False,
)
async def delete_resource(
    request: Request, session: DavSession, user: DavUser, username: str, slug: str, href: str
) -> Response:
    assert_same_user(username, user)
    return await cal_resource.delete_resource(request, session, user, username, slug, href)


@dav_route(router, "/dav/calendars/{username}/{slug}/{href}", "PROPFIND")
async def propfind_resource(
    request: Request, session: DavSession, user: DavUser, username: str, slug: str, href: str
) -> Response:
    assert_same_user(username, user)
    return await cal_resource.propfind_resource(request, session, user, username, slug, href)
