"""覆盖层 ICS 合成：href、PUT 意图、expand 里省略 hide。"""

from __future__ import annotations

import pytest

from meridian.core.ids import is_valid_href
from meridian.db.types import OverlayKind, OverlayScope
from meridian.domain.overlay.schemas import OverlayRow
from meridian.domain.overlay.synthesize import (
    apply_expand_overlay,
    overlay_add_href,
    plan_overlay_put,
)
from meridian.formats.ical.parse import parse as parse_ical
from meridian.formats.ical.serialize import serialize
from meridian.formats.ical.structure import CalComponent, CalProp

pytestmark = pytest.mark.unit

_ORIGINAL = (
    "BEGIN:VCALENDAR\r\n"
    "VERSION:2.0\r\n"
    "BEGIN:VEVENT\r\n"
    "UID:series-1\r\n"
    "DTSTART:20260901T010000Z\r\n"
    "DTEND:20260901T020000Z\r\n"
    "RRULE:FREQ=DAILY;COUNT=3\r\n"
    "SUMMARY:原文\r\n"
    "END:VEVENT\r\n"
    "END:VCALENDAR\r\n"
)


def test_overlay_add_href_is_valid() -> None:
    uuid_href = overlay_add_href("123e4567-e89b-12d3-a456-426614174000")
    assert uuid_href == "overlay-123e4567-e89b-12d3-a456-426614174000.ics"
    assert is_valid_href(uuid_href)
    hashed = overlay_add_href("event@example.com")
    assert hashed.startswith("overlay-")
    assert hashed.endswith(".ics")
    assert is_valid_href(hashed)


def test_exdate_and_cancelled_become_hide_not_patch_status() -> None:
    incoming = (
        "BEGIN:VCALENDAR\r\n"
        "VERSION:2.0\r\n"
        "BEGIN:VEVENT\r\n"
        "UID:series-1\r\n"
        "DTSTART:20260901T010000Z\r\n"
        "DTEND:20260901T020000Z\r\n"
        "RRULE:FREQ=DAILY;COUNT=3\r\n"
        "EXDATE:20260902T010000Z\r\n"
        "SUMMARY:改标题\r\n"
        "END:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )
    plan = plan_overlay_put(
        original=parse_ical(_ORIGINAL, default_tzid="UTC"),
        incoming=parse_ical(incoming, default_tzid="UTC"),
    )
    assert plan.is_add is False
    assert plan.patch.get("summary") == "改标题"
    assert any(
        item.scope == "this" and item.recurrence_id == "20260902T010000Z" for item in plan.hides
    )
    assert "status" not in plan.patch

    cancelled = _ORIGINAL.replace("SUMMARY:原文", "STATUS:CANCELLED\r\nSUMMARY:原文")
    hide_all = plan_overlay_put(
        original=parse_ical(_ORIGINAL, default_tzid="UTC"),
        incoming=parse_ical(cancelled, default_tzid="UTC"),
    )
    assert any(item.scope == "all" for item in hide_all.hides)
    assert hide_all.patch.get("status") != "CANCELLED"


def test_expand_hide_omits_component_only_on_copy() -> None:
    tree = CalComponent(
        name="VCALENDAR",
        components=[
            CalComponent(
                name="VEVENT",
                props=[
                    CalProp("UID", (), "series-1"),
                    CalProp("DTSTART", (), "20260902T010000Z"),
                    CalProp("SUMMARY", (), "原文"),
                    CalProp("RECURRENCE-ID", (), "20260902T010000Z"),
                ],
            )
        ],
    )
    rows = [
        OverlayRow(
            id=1,
            collection_id=9,
            uid="series-1",
            resource_id=1,
            kind=OverlayKind.HIDE,
            scope=OverlayScope.THIS,
            recurrence_id="20260902T010000Z",
            range_start=None,
            patch={},
            overlay_rev=4,
        )
    ]
    overlaid = apply_expand_overlay(tree, rows, collection_id=9, default_tzid="UTC")
    assert overlaid.components == []
    assert len(tree.components) == 1
    assert tree.components[0].text("STATUS") is None
    original_bytes = serialize(tree)
    assert b"CANCELLED" not in original_bytes
    assert b"STATUS:CANCELLED" not in serialize(overlaid)
    assert b"VEVENT" not in serialize(overlaid)
