"""CardDAV addressbook-query 过滤器纯函数。"""

from __future__ import annotations

import pytest

from meridian.dav.carddav.query import matches_filter, parse_filter
from meridian.dav.webdav.xml import parse_xml
from meridian.formats.vcard.parse import parse as parse_vcard

pytestmark = pytest.mark.unit

_CARD = b"""BEGIN:VCARD
VERSION:3.0
UID:ada@x
FN:Ada Lovelace
EMAIL;TYPE=WORK:ada@example.com
TEL;TYPE=CELL:+15550100
NOTE:secret
END:VCARD
"""


def _filter(inner: str, *, test: str | None = None) -> str:
    attr = f' test="{test}"' if test is not None else ""
    return (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<C:addressbook-query xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:carddav">'
        "<D:prop><D:getetag/></D:prop>"
        f"<C:filter{attr}>{inner}</C:filter>"
        "</C:addressbook-query>"
    )


def test_default_anyof_matches_either_prop() -> None:
    card = parse_vcard(_CARD).card
    xml = _filter(
        '<C:prop-filter name="FN"><C:text-match>Nope</C:text-match></C:prop-filter>'
        '<C:prop-filter name="EMAIL"><C:text-match>ada@</C:text-match></C:prop-filter>'
    )
    filt = parse_filter(parse_xml(xml.encode()))
    assert filt.test == "anyof"
    assert matches_filter(card, filt) is True


def test_allof_requires_every_prop_filter() -> None:
    card = parse_vcard(_CARD).card
    xml = _filter(
        '<C:prop-filter name="FN"><C:text-match>Ada</C:text-match></C:prop-filter>'
        '<C:prop-filter name="NOTE"><C:text-match>missing</C:text-match></C:prop-filter>',
        test="allof",
    )
    filt = parse_filter(parse_xml(xml.encode()))
    assert matches_filter(card, filt) is False


def test_is_not_defined_and_param_filter() -> None:
    card = parse_vcard(_CARD).card
    missing = parse_filter(
        parse_xml(
            _filter('<C:prop-filter name="NICKNAME"><C:is-not-defined/></C:prop-filter>').encode()
        )
    )
    assert matches_filter(card, missing) is True
    typed = parse_filter(
        parse_xml(
            _filter(
                '<C:prop-filter name="TEL">'
                '<C:param-filter name="TYPE"><C:text-match>CELL</C:text-match></C:param-filter>'
                "</C:prop-filter>"
            ).encode()
        )
    )
    assert matches_filter(card, typed) is True
