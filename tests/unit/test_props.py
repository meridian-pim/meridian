"""WebDAV / CalDAV 属性注册表。"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from lxml import etree

from meridian.dav.webdav.multistatus import Propstat
from meridian.dav.webdav.props import (
    CollectionView,
    PrincipalView,
    PropContext,
    ResourceKind,
    ResourceView,
    evaluate_props,
    is_writable,
    requested_prop_names,
)
from meridian.dav.webdav.xml import (
    NS_CALDAV,
    NS_CARDDAV,
    NS_CS,
    NS_DAV,
    NS_ICAL,
    localname,
    parse_xml,
    qn,
    qn_caldav,
    qn_dav,
)
from meridian.domain.sync_journal.service import SyncJournalService

pytestmark = pytest.mark.unit

_UPDATED_AT = datetime(2026, 8, 17, 2, 45, tzinfo=UTC)


def _principal() -> PrincipalView:
    return PrincipalView(username="loong", display_name="Loong", email="loong@example.com")


def _collection(
    *, source_type: str = "local", show_original: bool = False, overlay_rev: int = 0
) -> CollectionView:
    return CollectionView(
        id=1,
        slug="calendar",
        name="Work",
        description="Work calendar",
        color="#FF00AA",
        display_order=9,
        source_type=source_type,
        supported_components=["VEVENT", "VTODO"],
        sync_seq=7,
        collection_type="calendar",
        href="/dav/calendars/loong/calendar/",
        overlay_rev=overlay_rev,
        show_original=show_original,
    )


def _resource() -> ResourceView:
    return ResourceView(
        href="abc.ics",
        etag='"etag-1"',
        content_type="text/calendar",
        size_bytes=128,
        component_type="VEVENT",
        updated_at=_UPDATED_AT,
        raw_data="BEGIN:VCALENDAR\nEND:VCALENDAR\n",
    )


def _collection_ctx(
    *, source_type: str = "local", show_original: bool = False, overlay_rev: int = 0
) -> PropContext:
    collection = _collection(
        source_type=source_type, show_original=show_original, overlay_rev=overlay_rev
    )
    return PropContext(
        kind=ResourceKind.COLLECTION,
        href=collection.href,
        principal=_principal(),
        collection=collection,
        overlay_rev=overlay_rev,
        show_original=show_original,
    )


def _resource_ctx() -> PropContext:
    collection = _collection()
    resource = _resource()
    return PropContext(
        kind=ResourceKind.RESOURCE,
        href=f"{collection.href}{resource.href}",
        principal=_principal(),
        collection=collection,
        resource=resource,
    )


def _principal_ctx() -> PropContext:
    return PropContext(
        kind=ResourceKind.PRINCIPAL,
        href="/dav/principals/loong/",
        principal=_principal(),
    )


def _ok_props(propstats: list[Propstat]) -> list[etree._Element]:
    for item in propstats:
        if item.status == 200:
            return item.props
    return []


def _find(props: list[etree._Element], ns: str, name: str) -> etree._Element | None:
    tag = qn(ns, name)
    for el in props:
        if el.tag == tag:
            return el
    return None


def _privilege_names(privset: etree._Element) -> set[str]:
    names: set[str] = set()
    for privilege in privset:
        if localname(privilege) != "privilege":
            continue
        for child in privilege:
            names.add(localname(child))
    return names


def test_requested_prop_names_none_is_allprop() -> None:
    assert requested_prop_names(None) == ("allprop", [])


def test_requested_prop_names_parses_displayname_and_getctag() -> None:
    root = parse_xml(
        b'<?xml version="1.0" encoding="UTF-8"?>'
        b'<D:propfind xmlns:D="DAV:" xmlns:CS="http://calendarserver.org/ns/">'
        b"<D:prop><D:displayname/><CS:getctag/></D:prop>"
        b"</D:propfind>"
    )
    mode, names = requested_prop_names(root)
    assert mode == "prop"
    assert names == [(NS_DAV, "displayname"), (NS_CS, "getctag")]


def test_evaluate_local_collection_live_properties() -> None:
    ctx = _collection_ctx()
    propstats = evaluate_props(
        [
            (NS_DAV, "displayname"),
            (NS_CS, "getctag"),
            (NS_DAV, "sync-token"),
            (NS_DAV, "resourcetype"),
            (NS_DAV, "current-user-privilege-set"),
        ],
        ctx,
    )
    ok = _ok_props(propstats)
    displayname = _find(ok, NS_DAV, "displayname")
    assert displayname is not None
    assert displayname.text == "Work"

    getctag = _find(ok, NS_CS, "getctag")
    assert getctag is not None
    assert getctag.text == "7"

    sync_token = _find(ok, NS_DAV, "sync-token")
    assert sync_token is not None
    assert sync_token.text == SyncJournalService().encode(1, 7)

    resourcetype = _find(ok, NS_DAV, "resourcetype")
    assert resourcetype is not None
    assert resourcetype.find(qn_dav("collection")) is not None
    assert resourcetype.find(qn_caldav("calendar")) is not None

    privset = _find(ok, NS_DAV, "current-user-privilege-set")
    assert privset is not None
    assert "write" in _privilege_names(privset)


def test_external_collection_privileges_are_read_only() -> None:
    ctx = _collection_ctx(source_type="external", show_original=True)
    propstats = evaluate_props([(NS_DAV, "current-user-privilege-set")], ctx)
    privset = _find(_ok_props(propstats), NS_DAV, "current-user-privilege-set")
    assert privset is not None
    names = _privilege_names(privset)
    assert "read" in names
    assert "write" not in names
    assert "write-content" not in names


def test_generated_collection_privileges_are_read_and_write_properties() -> None:
    ctx = _collection_ctx(source_type="generated", show_original=True)
    propstats = evaluate_props([(NS_DAV, "current-user-privilege-set")], ctx)
    privset = _find(_ok_props(propstats), NS_DAV, "current-user-privilege-set")
    assert privset is not None
    names = _privilege_names(privset)
    assert "read" in names
    assert "write-properties" in names
    assert "write" not in names
    assert "write-content" not in names
    assert "bind" not in names
    assert "unbind" not in names


def test_overlay_view_readonly_calendar_advertises_write_content() -> None:
    for source in ("external", "generated"):
        ctx = _collection_ctx(source_type=source, show_original=False, overlay_rev=3)
        propstats = evaluate_props(
            [
                (NS_DAV, "current-user-privilege-set"),
                (NS_DAV, "sync-token"),
                (NS_CS, "getctag"),
            ],
            ctx,
        )
        ok = _ok_props(propstats)
        privset = _find(ok, NS_DAV, "current-user-privilege-set")
        assert privset is not None
        names = _privilege_names(privset)
        assert "write-content" in names
        assert "write" in names
        token = _find(ok, NS_DAV, "sync-token")
        assert token is not None
        assert token.text == SyncJournalService().encode(1, 7, overlay_rev=3)
        ctag = _find(ok, NS_CS, "getctag")
        assert ctag is not None
        assert ctag.text == "7.3"


def test_resource_dead_properties_and_gmt_lastmodified() -> None:
    ctx = _resource_ctx()
    propstats = evaluate_props(
        [
            (NS_DAV, "getetag"),
            (NS_DAV, "getcontenttype"),
            (NS_DAV, "resourcetype"),
            (NS_DAV, "getlastmodified"),
        ],
        ctx,
    )
    ok = _ok_props(propstats)
    getetag = _find(ok, NS_DAV, "getetag")
    assert getetag is not None
    assert getetag.text == '"etag-1"'

    contenttype = _find(ok, NS_DAV, "getcontenttype")
    assert contenttype is not None
    assert contenttype.text is not None
    assert "component=VEVENT" in contenttype.text

    resourcetype = _find(ok, NS_DAV, "resourcetype")
    assert resourcetype is not None
    assert list(resourcetype) == []

    lastmod = _find(ok, NS_DAV, "getlastmodified")
    assert lastmod is not None
    assert lastmod.text == "Mon, 17 Aug 2026 02:45:00 GMT"


def test_unknown_prop_is_404_empty_element() -> None:
    ctx = _collection_ctx()
    propstats = evaluate_props([(NS_DAV, "no-such-prop")], ctx)
    assert len(propstats) == 1
    assert propstats[0].status == 404
    assert len(propstats[0].props) == 1
    missing = propstats[0].props[0]
    assert missing.tag == qn_dav("no-such-prop")
    assert missing.text is None
    assert list(missing) == []


def test_is_writable_only_for_known_collection_props() -> None:
    assert is_writable(NS_DAV, "displayname") is True
    assert is_writable(NS_CALDAV, "calendar-description") is True
    assert is_writable(NS_ICAL, "calendar-color") is True
    assert is_writable(NS_ICAL, "calendar-order") is True
    assert is_writable(NS_CARDDAV, "addressbook-description") is True
    assert is_writable(NS_DAV, "getetag") is False
    assert is_writable(NS_DAV, "resourcetype") is False
    assert is_writable(NS_CS, "getctag") is False
    assert is_writable(NS_CALDAV, "calendar-data") is False
    assert is_writable(NS_CARDDAV, "address-data") is False
    assert is_writable(NS_DAV, "no-such-prop") is False


def test_allprop_omits_calendar_data_unless_requested() -> None:
    collection_stats = evaluate_props(None, _collection_ctx(), mode="allprop")
    assert _find(_ok_props(collection_stats), NS_CALDAV, "calendar-data") is None

    resource_ctx = _resource_ctx()
    resource_allprop = evaluate_props(None, resource_ctx, mode="allprop")
    assert _find(_ok_props(resource_allprop), NS_CALDAV, "calendar-data") is None

    explicit = evaluate_props([(NS_CALDAV, "calendar-data")], resource_ctx)
    calendar_data = _find(_ok_props(explicit), NS_CALDAV, "calendar-data")
    assert calendar_data is not None
    assert calendar_data.text == "BEGIN:VCALENDAR\nEND:VCALENDAR\n"


def test_principal_home_set_and_address_hrefs() -> None:
    propstats = evaluate_props(
        [
            (NS_CALDAV, "calendar-home-set"),
            (NS_CARDDAV, "addressbook-home-set"),
            (NS_CALDAV, "calendar-user-address-set"),
        ],
        _principal_ctx(),
    )
    ok = _ok_props(propstats)

    calendar_home = _find(ok, NS_CALDAV, "calendar-home-set")
    assert calendar_home is not None
    calendar_href = calendar_home.find(qn_dav("href"))
    assert calendar_href is not None
    assert calendar_href.text == "/dav/calendars/loong/"

    addressbook_home = _find(ok, NS_CARDDAV, "addressbook-home-set")
    assert addressbook_home is not None
    addressbook_href = addressbook_home.find(qn_dav("href"))
    assert addressbook_href is not None
    assert addressbook_href.text == "/dav/addressbooks/loong/"

    addresses = _find(ok, NS_CALDAV, "calendar-user-address-set")
    assert addresses is not None
    hrefs = [el.text for el in addresses.findall(qn_dav("href"))]
    assert hrefs == ["/dav/principals/loong/", "mailto:loong@example.com"]


def test_calendar_color_and_order_present() -> None:
    propstats = evaluate_props(
        [(NS_ICAL, "calendar-color"), (NS_ICAL, "calendar-order")],
        _collection_ctx(),
    )
    ok = _ok_props(propstats)
    color = _find(ok, NS_ICAL, "calendar-color")
    assert color is not None
    assert color.text == "#FF00AA"
    order = _find(ok, NS_ICAL, "calendar-order")
    assert order is not None
    assert order.text == "9"


def _addressbook_collection() -> CollectionView:
    return CollectionView(
        id=2,
        slug="contacts",
        name="Contacts",
        description="People",
        color=None,
        display_order=1,
        source_type="local",
        supported_components=["VCARD"],
        sync_seq=3,
        collection_type="addressbook",
        href="/dav/addressbooks/loong/contacts/",
    )


def test_addressbook_collection_carddav_props() -> None:
    collection = _addressbook_collection()
    ctx = PropContext(
        kind=ResourceKind.COLLECTION,
        href=collection.href,
        principal=_principal(),
        collection=collection,
        max_resource_size=10 * 1024 * 1024,
    )
    propstats = evaluate_props(
        [
            (NS_DAV, "resourcetype"),
            (NS_CARDDAV, "addressbook-description"),
            (NS_CARDDAV, "supported-address-data"),
            (NS_CARDDAV, "max-resource-size"),
            (NS_CALDAV, "max-resource-size"),
            (NS_DAV, "supported-report-set"),
        ],
        ctx,
    )
    ok = _ok_props(propstats)
    missing = [item for item in propstats if item.status == 404]
    resourcetype = _find(ok, NS_DAV, "resourcetype")
    assert resourcetype is not None
    assert resourcetype.find(qn(NS_CARDDAV, "addressbook")) is not None
    description = _find(ok, NS_CARDDAV, "addressbook-description")
    assert description is not None
    assert description.text == "People"
    supported = _find(ok, NS_CARDDAV, "supported-address-data")
    assert supported is not None
    versions = {el.get("version") for el in supported}
    assert versions == {"3.0", "4.0"}
    card_max = _find(ok, NS_CARDDAV, "max-resource-size")
    assert card_max is not None
    assert card_max.text == str(10 * 1024 * 1024)
    assert _find(ok, NS_CALDAV, "max-resource-size") is None
    assert missing
    reports = _find(ok, NS_DAV, "supported-report-set")
    assert reports is not None
    report_xml = etree.tostring(reports)
    assert b"addressbook-query" in report_xml
    assert b"addressbook-multiget" in report_xml
    assert b"sync-collection" in report_xml
    assert b"calendar-query" not in report_xml


def test_vcard_getcontenttype_and_address_data() -> None:
    collection = _addressbook_collection()
    resource = ResourceView(
        href="ada.vcf",
        etag='"etag-v"',
        content_type="text/vcard",
        size_bytes=32,
        component_type="VCARD",
        updated_at=_UPDATED_AT,
        raw_data="BEGIN:VCARD\nUID:ada\nEND:VCARD\n",
    )
    ctx = PropContext(
        kind=ResourceKind.RESOURCE,
        href=f"{collection.href}{resource.href}",
        principal=_principal(),
        collection=collection,
        resource=resource,
    )
    propstats = evaluate_props(
        [(NS_DAV, "getcontenttype"), (NS_CARDDAV, "address-data"), (NS_CALDAV, "calendar-data")],
        ctx,
    )
    ok = _ok_props(propstats)
    contenttype = _find(ok, NS_DAV, "getcontenttype")
    assert contenttype is not None
    assert contenttype.text == "text/vcard; charset=utf-8"
    address_data = _find(ok, NS_CARDDAV, "address-data")
    assert address_data is not None
    assert address_data.text is not None
    assert "BEGIN:VCARD" in address_data.text
    assert _find(ok, NS_CALDAV, "calendar-data") is None
    allprop = evaluate_props(None, ctx, mode="allprop")
    assert _find(_ok_props(allprop), NS_CARDDAV, "address-data") is None
