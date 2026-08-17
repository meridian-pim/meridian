"""DAV / CalDAV / CardDAV HTTP routes.

Well-known redirects and OPTIONS live here. PROPFIND / PUT / REPORT etc.
delegate to ``meridian.dav.caldav.*`` and ``meridian.dav.carddav.*``.

Path parameter is ``username`` (not ``user``) so it does not collide with the
authenticated-principal dependency.

``/dav/`` and ``/compat/`` share the same handlers. View (Full vs Compat) is
bound from the URL in ``bind_dav_view``.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from starlette.responses import RedirectResponse, Response

from meridian.dav.caldav import collection as cal_collection
from meridian.dav.caldav import discovery as cal_discovery
from meridian.dav.caldav import report as cal_report
from meridian.dav.caldav import resource as cal_resource
from meridian.dav.carddav import collection as ab_collection
from meridian.dav.carddav import discovery as ab_discovery
from meridian.dav.carddav import report as ab_report
from meridian.dav.carddav import resource as ab_resource
from meridian.dav.deps import DavSession, DavUser, assert_same_user, bind_dav_view
from meridian.dav.methods import DAV_COMPLIANCE, WELL_KNOWN_METHODS, dav_route

router = APIRouter(dependencies=[Depends(bind_dav_view)])

_ALLOW_ROOT = "OPTIONS, PROPFIND"
_ALLOW_PRINCIPAL = "OPTIONS, PROPFIND"
_ALLOW_HOME = "OPTIONS, PROPFIND, MKCALENDAR"
_ALLOW_COLLECTION = "OPTIONS, PROPFIND, PROPPATCH, REPORT, MKCALENDAR, DELETE"
_ALLOW_AB_HOME = "OPTIONS, PROPFIND, MKCOL"
_ALLOW_AB_COLLECTION = "OPTIONS, PROPFIND, PROPPATCH, REPORT, MKCOL, DELETE"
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


def options_root() -> Response:
    return _options(_ALLOW_ROOT)


async def propfind_root(request: Request, session: DavSession, user: DavUser) -> Response:
    return await cal_discovery.propfind_root(request, session, user)


def options_principal_noslash(request: Request) -> RedirectResponse:
    return _slash_redirect(request)


def options_principal() -> Response:
    return _options(_ALLOW_PRINCIPAL)


async def propfind_principal_noslash(request: Request) -> RedirectResponse:
    return _slash_redirect(request)


async def propfind_principal(
    request: Request, session: DavSession, user: DavUser, username: str
) -> Response:
    assert_same_user(username, user)
    return await cal_discovery.propfind_principal(request, session, user, username)


def options_home_noslash(request: Request) -> RedirectResponse:
    return _slash_redirect(request)


def options_home() -> Response:
    return _options(_ALLOW_HOME)


async def propfind_home_noslash(request: Request) -> RedirectResponse:
    return _slash_redirect(request)


async def propfind_home(
    request: Request, session: DavSession, user: DavUser, username: str
) -> Response:
    assert_same_user(username, user)
    return await cal_discovery.propfind_home(request, session, user, username)


async def mkcalendar_on_home() -> Response:
    return Response(status_code=403)


def options_collection_noslash(request: Request) -> RedirectResponse:
    return _slash_redirect(request)


def options_collection() -> Response:
    return _options(_ALLOW_COLLECTION)


async def collection_noslash(request: Request) -> RedirectResponse:
    return _slash_redirect(request)


async def propfind_collection(
    request: Request, session: DavSession, user: DavUser, username: str, slug: str
) -> Response:
    assert_same_user(username, user)
    return await cal_collection.propfind_collection(request, session, user, username, slug)


async def proppatch_collection(
    request: Request, session: DavSession, user: DavUser, username: str, slug: str
) -> Response:
    assert_same_user(username, user)
    return await cal_collection.proppatch_collection(request, session, user, username, slug)


async def mkcalendar(
    request: Request, session: DavSession, user: DavUser, username: str, slug: str
) -> Response:
    assert_same_user(username, user)
    return await cal_collection.mkcalendar(request, session, user, username, slug)


async def delete_collection(
    request: Request, session: DavSession, user: DavUser, username: str, slug: str
) -> Response:
    assert_same_user(username, user)
    return await cal_collection.delete_collection(request, session, user, username, slug)


async def report_collection(
    request: Request, session: DavSession, user: DavUser, username: str, slug: str
) -> Response:
    assert_same_user(username, user)
    return await cal_report.report_collection(request, session, user, username, slug)


def options_resource() -> Response:
    return _options(_ALLOW_RESOURCE)


async def get_resource(
    request: Request, session: DavSession, user: DavUser, username: str, slug: str, href: str
) -> Response:
    assert_same_user(username, user)
    return await cal_resource.get_resource(request, session, user, username, slug, href)


async def head_resource(
    request: Request, session: DavSession, user: DavUser, username: str, slug: str, href: str
) -> Response:
    assert_same_user(username, user)
    return await cal_resource.head_resource(request, session, user, username, slug, href)


async def put_resource(
    request: Request, session: DavSession, user: DavUser, username: str, slug: str, href: str
) -> Response:
    assert_same_user(username, user)
    return await cal_resource.put_resource(request, session, user, username, slug, href)


async def delete_resource(
    request: Request, session: DavSession, user: DavUser, username: str, slug: str, href: str
) -> Response:
    assert_same_user(username, user)
    return await cal_resource.delete_resource(request, session, user, username, slug, href)


async def propfind_resource(
    request: Request, session: DavSession, user: DavUser, username: str, slug: str, href: str
) -> Response:
    assert_same_user(username, user)
    return await cal_resource.propfind_resource(request, session, user, username, slug, href)


def register_caldav_routes(app: APIRouter, prefix: str) -> None:
    """Mount the CalDAV tree at *prefix* (``/dav`` or ``/compat``)."""
    tag = prefix.strip("/")

    def add(path: str, methods: list[str], endpoint: Any, suffix: str) -> None:
        app.add_api_route(
            path,
            endpoint,
            methods=methods,
            include_in_schema=False,
            name=f"{tag}_{suffix}",
        )

    def dav(path: str, method: str, endpoint: Any, suffix: str) -> None:
        dav_route(app, path, method, name=f"{tag}_{suffix}")(endpoint)

    add(f"{prefix}", ["OPTIONS"], options_root, "options_root_noslash")
    add(f"{prefix}/", ["OPTIONS"], options_root, "options_root")
    dav(f"{prefix}/", "PROPFIND", propfind_root, "propfind_root")

    add(
        f"{prefix}/principals/{{username}}",
        ["OPTIONS"],
        options_principal_noslash,
        "options_principal_noslash",
    )
    add(
        f"{prefix}/principals/{{username}}/",
        ["OPTIONS"],
        options_principal,
        "options_principal",
    )
    dav(
        f"{prefix}/principals/{{username}}",
        "PROPFIND",
        propfind_principal_noslash,
        "propfind_principal_noslash",
    )
    dav(
        f"{prefix}/principals/{{username}}/",
        "PROPFIND",
        propfind_principal,
        "propfind_principal",
    )

    add(
        f"{prefix}/calendars/{{username}}",
        ["OPTIONS"],
        options_home_noslash,
        "options_home_noslash",
    )
    add(f"{prefix}/calendars/{{username}}/", ["OPTIONS"], options_home, "options_home")
    dav(
        f"{prefix}/calendars/{{username}}",
        "PROPFIND",
        propfind_home_noslash,
        "propfind_home_noslash",
    )
    dav(f"{prefix}/calendars/{{username}}/", "PROPFIND", propfind_home, "propfind_home")
    dav(
        f"{prefix}/calendars/{{username}}/",
        "MKCALENDAR",
        mkcalendar_on_home,
        "mkcalendar_on_home",
    )

    add(
        f"{prefix}/calendars/{{username}}/{{slug}}",
        ["OPTIONS"],
        options_collection_noslash,
        "options_collection_noslash",
    )
    add(
        f"{prefix}/calendars/{{username}}/{{slug}}/",
        ["OPTIONS"],
        options_collection,
        "options_collection",
    )
    for method in ("PROPFIND", "PROPPATCH", "REPORT", "MKCALENDAR", "DELETE"):
        dav(
            f"{prefix}/calendars/{{username}}/{{slug}}",
            method,
            collection_noslash,
            f"collection_noslash_{method.lower()}",
        )
    dav(
        f"{prefix}/calendars/{{username}}/{{slug}}/",
        "PROPFIND",
        propfind_collection,
        "propfind_collection",
    )
    dav(
        f"{prefix}/calendars/{{username}}/{{slug}}/",
        "PROPPATCH",
        proppatch_collection,
        "proppatch_collection",
    )
    dav(f"{prefix}/calendars/{{username}}/{{slug}}/", "MKCALENDAR", mkcalendar, "mkcalendar")
    dav(
        f"{prefix}/calendars/{{username}}/{{slug}}/",
        "DELETE",
        delete_collection,
        "delete_collection",
    )
    dav(
        f"{prefix}/calendars/{{username}}/{{slug}}/",
        "REPORT",
        report_collection,
        "report_collection",
    )

    add(
        f"{prefix}/calendars/{{username}}/{{slug}}/{{href}}",
        ["OPTIONS"],
        options_resource,
        "options_resource",
    )
    add(
        f"{prefix}/calendars/{{username}}/{{slug}}/{{href}}",
        ["GET"],
        get_resource,
        "get_resource",
    )
    add(
        f"{prefix}/calendars/{{username}}/{{slug}}/{{href}}",
        ["HEAD"],
        head_resource,
        "head_resource",
    )
    add(
        f"{prefix}/calendars/{{username}}/{{slug}}/{{href}}",
        ["PUT"],
        put_resource,
        "put_resource",
    )
    add(
        f"{prefix}/calendars/{{username}}/{{slug}}/{{href}}",
        ["DELETE"],
        delete_resource,
        "delete_resource",
    )
    dav(
        f"{prefix}/calendars/{{username}}/{{slug}}/{{href}}",
        "PROPFIND",
        propfind_resource,
        "propfind_resource",
    )


def options_ab_home() -> Response:
    return _options(_ALLOW_AB_HOME)


def options_ab_collection() -> Response:
    return _options(_ALLOW_AB_COLLECTION)


async def mkcol_on_home() -> Response:
    return Response(status_code=403)


async def propfind_ab_home(
    request: Request, session: DavSession, user: DavUser, username: str
) -> Response:
    assert_same_user(username, user)
    return await ab_discovery.propfind_home(request, session, user, username)


async def propfind_ab_collection(
    request: Request, session: DavSession, user: DavUser, username: str, slug: str
) -> Response:
    assert_same_user(username, user)
    return await ab_collection.propfind_collection(request, session, user, username, slug)


async def proppatch_ab_collection(
    request: Request, session: DavSession, user: DavUser, username: str, slug: str
) -> Response:
    assert_same_user(username, user)
    return await ab_collection.proppatch_collection(request, session, user, username, slug)


async def mkcol_collection(
    request: Request, session: DavSession, user: DavUser, username: str, slug: str
) -> Response:
    assert_same_user(username, user)
    return await ab_collection.mkcol(request, session, user, username, slug)


async def delete_ab_collection(
    request: Request, session: DavSession, user: DavUser, username: str, slug: str
) -> Response:
    assert_same_user(username, user)
    return await ab_collection.delete_collection(request, session, user, username, slug)


async def report_ab_collection(
    request: Request, session: DavSession, user: DavUser, username: str, slug: str
) -> Response:
    assert_same_user(username, user)
    return await ab_report.report_collection(request, session, user, username, slug)


async def get_ab_resource(
    request: Request, session: DavSession, user: DavUser, username: str, slug: str, href: str
) -> Response:
    assert_same_user(username, user)
    return await ab_resource.get_resource(request, session, user, username, slug, href)


async def head_ab_resource(
    request: Request, session: DavSession, user: DavUser, username: str, slug: str, href: str
) -> Response:
    assert_same_user(username, user)
    return await ab_resource.head_resource(request, session, user, username, slug, href)


async def put_ab_resource(
    request: Request, session: DavSession, user: DavUser, username: str, slug: str, href: str
) -> Response:
    assert_same_user(username, user)
    return await ab_resource.put_resource(request, session, user, username, slug, href)


async def delete_ab_resource(
    request: Request, session: DavSession, user: DavUser, username: str, slug: str, href: str
) -> Response:
    assert_same_user(username, user)
    return await ab_resource.delete_resource(request, session, user, username, slug, href)


async def propfind_ab_resource(
    request: Request, session: DavSession, user: DavUser, username: str, slug: str, href: str
) -> Response:
    assert_same_user(username, user)
    return await ab_resource.propfind_resource(request, session, user, username, slug, href)


def register_carddav_routes(app: APIRouter, prefix: str) -> None:
    """Mount the CardDAV tree at *prefix* (``/dav`` or ``/compat``)."""
    tag = prefix.strip("/")

    def add(path: str, methods: list[str], endpoint: Any, suffix: str) -> None:
        app.add_api_route(
            path,
            endpoint,
            methods=methods,
            include_in_schema=False,
            name=f"{tag}_{suffix}",
        )

    def dav(path: str, method: str, endpoint: Any, suffix: str) -> None:
        dav_route(app, path, method, name=f"{tag}_{suffix}")(endpoint)

    add(
        f"{prefix}/addressbooks/{{username}}",
        ["OPTIONS"],
        options_home_noslash,
        "ab_options_home_noslash",
    )
    add(
        f"{prefix}/addressbooks/{{username}}/",
        ["OPTIONS"],
        options_ab_home,
        "ab_options_home",
    )
    dav(
        f"{prefix}/addressbooks/{{username}}",
        "PROPFIND",
        propfind_home_noslash,
        "ab_propfind_home_noslash",
    )
    dav(
        f"{prefix}/addressbooks/{{username}}/",
        "PROPFIND",
        propfind_ab_home,
        "ab_propfind_home",
    )
    dav(
        f"{prefix}/addressbooks/{{username}}/",
        "MKCOL",
        mkcol_on_home,
        "ab_mkcol_on_home",
    )

    add(
        f"{prefix}/addressbooks/{{username}}/{{slug}}",
        ["OPTIONS"],
        options_collection_noslash,
        "ab_options_collection_noslash",
    )
    add(
        f"{prefix}/addressbooks/{{username}}/{{slug}}/",
        ["OPTIONS"],
        options_ab_collection,
        "ab_options_collection",
    )
    for method in ("PROPFIND", "PROPPATCH", "REPORT", "MKCOL", "DELETE"):
        dav(
            f"{prefix}/addressbooks/{{username}}/{{slug}}",
            method,
            collection_noslash,
            f"ab_collection_noslash_{method.lower()}",
        )
    dav(
        f"{prefix}/addressbooks/{{username}}/{{slug}}/",
        "PROPFIND",
        propfind_ab_collection,
        "ab_propfind_collection",
    )
    dav(
        f"{prefix}/addressbooks/{{username}}/{{slug}}/",
        "PROPPATCH",
        proppatch_ab_collection,
        "ab_proppatch_collection",
    )
    dav(
        f"{prefix}/addressbooks/{{username}}/{{slug}}/",
        "MKCOL",
        mkcol_collection,
        "ab_mkcol",
    )
    dav(
        f"{prefix}/addressbooks/{{username}}/{{slug}}/",
        "DELETE",
        delete_ab_collection,
        "ab_delete_collection",
    )
    dav(
        f"{prefix}/addressbooks/{{username}}/{{slug}}/",
        "REPORT",
        report_ab_collection,
        "ab_report_collection",
    )

    add(
        f"{prefix}/addressbooks/{{username}}/{{slug}}/{{href}}",
        ["OPTIONS"],
        options_resource,
        "ab_options_resource",
    )
    add(
        f"{prefix}/addressbooks/{{username}}/{{slug}}/{{href}}",
        ["GET"],
        get_ab_resource,
        "ab_get_resource",
    )
    add(
        f"{prefix}/addressbooks/{{username}}/{{slug}}/{{href}}",
        ["HEAD"],
        head_ab_resource,
        "ab_head_resource",
    )
    add(
        f"{prefix}/addressbooks/{{username}}/{{slug}}/{{href}}",
        ["PUT"],
        put_ab_resource,
        "ab_put_resource",
    )
    add(
        f"{prefix}/addressbooks/{{username}}/{{slug}}/{{href}}",
        ["DELETE"],
        delete_ab_resource,
        "ab_delete_resource",
    )
    dav(
        f"{prefix}/addressbooks/{{username}}/{{slug}}/{{href}}",
        "PROPFIND",
        propfind_ab_resource,
        "ab_propfind_resource",
    )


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

register_caldav_routes(router, "/dav")
register_caldav_routes(router, "/compat")
register_carddav_routes(router, "/dav")
register_carddav_routes(router, "/compat")
