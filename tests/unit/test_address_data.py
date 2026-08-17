"""address-data 部分检索。"""

from __future__ import annotations

import pytest

from meridian.dav.carddav.address_data import parse_address_data_element, render_address_data
from meridian.dav.webdav.xml import parse_xml

pytestmark = pytest.mark.unit

_RAW = (
    "BEGIN:VCARD\r\n"
    "VERSION:3.0\r\n"
    "UID:ada@x\r\n"
    "FN:Ada Lovelace\r\n"
    "NOTE:secret\r\n"
    "PHOTO;ENCODING=b;TYPE=JPEG:/9j/aaaa\r\n"
    "item1.TEL:+1555\r\n"
    "item1.X-ABLABEL:Home\r\n"
    "END:VCARD\r\n"
)


def test_subset_drops_photo_keeps_group_label() -> None:
    xml = (
        '<C:address-data xmlns:C="urn:ietf:params:xml:ns:carddav">'
        '<C:prop name="UID"/><C:prop name="FN"/><C:prop name="TEL"/>'
        "</C:address-data>"
    )
    spec = parse_address_data_element(parse_xml(xml.encode()))
    out = render_address_data(_RAW, spec).upper()
    assert "UID:ADA@X" in out
    assert "FN:ADA LOVELACE" in out
    assert "PHOTO" not in out
    assert "SECRET" not in out
    assert "X-ABLABEL" in out
    assert "VERSION" in out


def test_version_attribute_converts() -> None:
    el = parse_xml(b'<C:address-data xmlns:C="urn:ietf:params:xml:ns:carddav" version="4.0"/>')
    spec = parse_address_data_element(el)
    assert spec.version == "4.0"
    out = render_address_data(_RAW, spec)
    assert "VERSION:4.0" in out.replace("\r\n", "\n")
