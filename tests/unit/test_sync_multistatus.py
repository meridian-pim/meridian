"""207 Multi-Status 解析。"""

from __future__ import annotations

import pytest

from meridian.core.errors import InvalidPayloadError
from meridian.sync.multistatus import (
    href_filename,
    is_valid_sync_token_error,
    parse_multistatus,
)

pytestmark = pytest.mark.unit

_NS = (
    'xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav" '
    'xmlns:CS="http://calendarserver.org/ns/"'
)


def test_parse_propstat_200_getetag_and_displayname() -> None:
    body = f"""<?xml version="1.0" encoding="utf-8"?>
<D:multistatus {_NS}>
  <D:response>
    <D:href>/dav/calendars/alice/work/event.ics</D:href>
    <D:propstat>
      <D:prop>
        <D:getetag>"etag-1"</D:getetag>
        <D:displayname>Work event</D:displayname>
      </D:prop>
      <D:status>HTTP/1.1 200 OK</D:status>
    </D:propstat>
  </D:response>
</D:multistatus>
""".encode()
    parsed = parse_multistatus(body)
    assert len(parsed.responses) == 1
    item = parsed.responses[0]
    assert item.href == "/dav/calendars/alice/work/event.ics"
    assert item.status == 200
    assert item.etag == '"etag-1"'
    assert item.displayname == "Work event"
    assert item.is_deleted is False
    names = {(prop.namespace, prop.name) for prop in item.props}
    assert ("DAV:", "getetag") in names
    assert ("DAV:", "displayname") in names


def test_parse_sync_collection_delete_response_level_404() -> None:
    body = f"""<?xml version="1.0" encoding="utf-8"?>
<D:multistatus {_NS}>
  <D:response>
    <D:href>/dav/calendars/alice/work/gone.ics</D:href>
    <D:status>HTTP/1.1 404 Not Found</D:status>
  </D:response>
</D:multistatus>
""".encode()
    parsed = parse_multistatus(body)
    item = parsed.responses[0]
    assert item.status == 404
    assert item.is_deleted is True
    assert item.etag is None
    assert item.props == ()


def test_parse_sync_token_extra_child() -> None:
    body = f"""<?xml version="1.0" encoding="utf-8"?>
<D:multistatus {_NS}>
  <D:response>
    <D:href>/dav/calendars/alice/work/</D:href>
    <D:propstat>
      <D:prop>
        <D:getetag>"col"</D:getetag>
        <D:sync-token>http://example.com/ns/sync/inside-response</D:sync-token>
      </D:prop>
      <D:status>HTTP/1.1 200 OK</D:status>
    </D:propstat>
  </D:response>
  <D:sync-token>http://example.com/ns/sync/99</D:sync-token>
</D:multistatus>
""".encode()
    parsed = parse_multistatus(body)
    assert parsed.sync_token == "http://example.com/ns/sync/99"


def test_parse_truncated_flag() -> None:
    body = f"""<?xml version="1.0" encoding="utf-8"?>
<D:multistatus {_NS}>
  <D:response>
    <D:href>/dav/calendars/alice/work/a.ics</D:href>
    <D:propstat>
      <D:prop><D:getetag>"a"</D:getetag></D:prop>
      <D:status>HTTP/1.1 200</D:status>
    </D:propstat>
  </D:response>
  <D:number-of-matches-within-limits/>
</D:multistatus>
""".encode()
    parsed = parse_multistatus(body)
    assert parsed.truncated is True
    assert parsed.responses[0].status == 200


def test_parse_resourcetype_collection_and_calendar() -> None:
    body = f"""<?xml version="1.0" encoding="utf-8"?>
<D:multistatus {_NS}>
  <D:response>
    <D:href>/dav/calendars/alice/work/</D:href>
    <D:propstat>
      <D:prop>
        <D:displayname>Work</D:displayname>
        <CS:getctag>42</CS:getctag>
        <D:resourcetype>
          <D:collection/>
          <C:calendar/>
        </D:resourcetype>
      </D:prop>
      <D:status>HTTP/1.1 200 OK</D:status>
    </D:propstat>
  </D:response>
</D:multistatus>
""".encode()
    parsed = parse_multistatus(body)
    item = parsed.responses[0]
    assert item.is_collection is True
    assert item.is_calendar is True
    assert item.ctag == "42"
    resourcetype = next(prop for prop in item.props if prop.name == "resourcetype")
    assert resourcetype.text is None
    assert resourcetype.element_localnames == ("collection", "calendar")


def test_is_valid_sync_token_error_true_and_false() -> None:
    error_body = (
        b'<?xml version="1.0" encoding="utf-8"?>'
        b'<D:error xmlns:D="DAV:"><D:valid-sync-token/></D:error>'
    )
    assert is_valid_sync_token_error(403, error_body) is True
    assert is_valid_sync_token_error(500, error_body) is True
    assert is_valid_sync_token_error(403, b"") is False
    assert is_valid_sync_token_error(403, b"<not-xml") is False
    other = b'<?xml version="1.0"?><D:error xmlns:D="DAV:"><D:need-privileges/></D:error>'
    assert is_valid_sync_token_error(403, other) is False


def test_malformed_xml_raises_invalid_payload() -> None:
    with pytest.raises(InvalidPayloadError):
        parse_multistatus(b"<not closed")
    with pytest.raises(InvalidPayloadError):
        parse_multistatus(b"")
    with pytest.raises(InvalidPayloadError, match="multistatus"):
        parse_multistatus(b'<?xml version="1.0"?><D:error xmlns:D="DAV:"/>')


def test_href_filename_unquotes_last_segment() -> None:
    assert href_filename("/dav/calendars/alice/work/my%20event.ics") == "my event.ics"
    assert href_filename("https://example.com/cal/foo.ics?x=1") == "foo.ics"
    assert href_filename("/dav/calendars/alice/work/") == "work"
