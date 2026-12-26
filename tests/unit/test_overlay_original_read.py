"""覆盖层原文按实例解析。"""

import pytest

from meridian.api.v1._serializers import original_overlay_fields
from meridian.core.errors import InvalidPayloadError, NotFoundError
from meridian.db.types import OverlayKind, OverlayScope
from meridian.domain.overlay.schemas import OverlayRow


def test_original_recurring_instance_and_exception() -> None:
    raw = "\r\n".join(
        [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "BEGIN:VEVENT",
            "UID:test",
            "DTSTART;TZID=Asia/Shanghai:20261201T090000",
            "DTEND;TZID=Asia/Shanghai:20261201T100000",
            "RRULE:FREQ=DAILY;COUNT=3",
            "SUMMARY:原文\\,标题",
            "END:VEVENT",
            "BEGIN:VEVENT",
            "UID:test",
            "RECURRENCE-ID;TZID=Asia/Shanghai:20261202T090000",
            "DTSTART;TZID=Asia/Shanghai:20261202T110000",
            "DTEND;TZID=Asia/Shanghai:20261202T120000",
            "SUMMARY:例外",
            "DESCRIPTION:一\\n二",
            "END:VEVENT",
            "END:VCALENDAR",
            "",
        ]
    )
    ordinary = original_overlay_fields(raw, "UTC", "20261203T090000")
    assert ordinary["start"] == "2026-12-03T09:00:00+08:00"
    assert ordinary["end"] == "2026-12-03T10:00:00+08:00"
    assert ordinary["summary"] == "原文,标题"
    assert ordinary["description"] is None
    exception = original_overlay_fields(raw, "UTC", "20261202T090000")
    assert exception["start"] == "2026-12-02T11:00:00+08:00"
    assert exception["summary"] == "例外"
    assert exception["description"] == "一\n二"
    moved = raw.replace("DTEND;TZID=Asia/Shanghai:20261202T120000\r\n", "")
    assert (
        original_overlay_fields(moved, "UTC", "20261202T090000")["end"]
        == "2026-12-02T12:00:00+08:00"
    )
    with pytest.raises(NotFoundError):
        original_overlay_fields(raw, "UTC", "20261204T090000")
    for invalid in ("20260230T090000", "99991231T090000"):
        with pytest.raises(InvalidPayloadError):
            original_overlay_fields(raw, "UTC", invalid)


@pytest.mark.parametrize("component_type", ["VEVENT", "VTODO"])
def test_exception_missing_text_respects_component_semantics(component_type: str) -> None:
    raw = "\r\n".join(
        [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            f"BEGIN:{component_type}",
            "UID:fields",
            "DTSTART:20261201T090000Z",
            "DTEND:20261201T100000Z",
            "RRULE:FREQ=DAILY;COUNT=2",
            "SUMMARY:master",
            "DESCRIPTION:master description",
            "LOCATION:master location",
            "STATUS:CONFIRMED",
            f"END:{component_type}",
            f"BEGIN:{component_type}",
            "UID:fields",
            "RECURRENCE-ID:20261202T090000Z",
            "DTSTART:20261202T090000Z",
            "DTEND:20261202T100000Z",
            "SUMMARY:",
            f"END:{component_type}",
            "END:VCALENDAR",
            "",
        ]
    )
    fields = original_overlay_fields(raw, "UTC", "20261202T090000Z")
    assert fields["summary"] == ""
    expected = None if component_type == "VEVENT" else "master description"
    assert fields["description"] == expected
    expected = None if component_type == "VEVENT" else "master location"
    assert fields["location"] == expected
    expected = None if component_type == "VEVENT" else "CONFIRMED"
    assert fields["status"] == expected
    assert fields["current_text"]["description"] == fields["description"]
    assert fields["start"] == "2026-12-02T09:00:00+00:00"
    without_summary = original_overlay_fields(
        raw.replace("SUMMARY:\r\n", ""), "UTC", "20261202T090000Z"
    )
    assert without_summary["summary"] == (None if component_type == "VEVENT" else "master")


def test_all_day_task_due_only() -> None:
    raw = "\r\n".join(
        [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "BEGIN:VTODO",
            "UID:todo",
            "DUE;VALUE=DATE:20261201",
            "RRULE:FREQ=DAILY;COUNT=2",
            "END:VTODO",
            "END:VCALENDAR",
            "",
        ]
    )
    result = original_overlay_fields(raw, "UTC", "20261202")
    assert result["start"] is None
    assert result["due"] == "2026-12-02"
    assert result["summary"] is None


def test_task_dst_and_exception() -> None:
    raw = "\r\n".join(
        [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "BEGIN:VTODO",
            "UID:dst",
            "DTSTART;TZID=America/New_York:20260307T090000",
            "DUE;TZID=America/New_York:20260307T100000",
            "RRULE:FREQ=DAILY;COUNT=3",
            "SUMMARY:原文",
            "END:VTODO",
            "BEGIN:VTODO",
            "UID:dst",
            "RECURRENCE-ID;TZID=America/New_York:20260309T090000",
            "DTSTART;TZID=America/New_York:20260309T120000",
            "DUE;TZID=America/New_York:20260309T130000",
            "SUMMARY:例外",
            "END:VTODO",
            "END:VCALENDAR",
            "",
        ]
    )
    daylight = original_overlay_fields(raw, "UTC", "20260308T090000")
    assert daylight["start"] == "2026-03-08T09:00:00-04:00"
    assert daylight["due"] == "2026-03-08T10:00:00-04:00"
    assert daylight["current_text"]["due"] == daylight["due"]
    edited = original_overlay_fields(
        raw,
        "UTC",
        "20260308T090000",
        [
            OverlayRow(
                id=1,
                collection_id=1,
                uid="dst",
                resource_id=1,
                kind=OverlayKind.PATCH,
                scope=OverlayScope.THIS,
                recurrence_id="20260308T090000",
                range_start=None,
                patch={"due": "2026-03-08T11:30:00-04:00"},
                overlay_rev=1,
            )
        ],
    )
    assert edited["due"] == daylight["due"]
    assert edited["current_text"]["due"] == "2026-03-08T11:30:00-04:00"
    exception = original_overlay_fields(raw, "UTC", "20260309T090000")
    assert exception["summary"] == "例外"
    assert exception["start"] == "2026-03-09T12:00:00-04:00"
    assert exception["due"] == "2026-03-09T13:00:00-04:00"


def test_restorable_fields_follow_exact_window_and_include_all_rows() -> None:
    """字段可恢复范围与写接口选择的窗口一致。"""
    from datetime import UTC, datetime

    raw = "\r\n".join(
        [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "BEGIN:VEVENT",
            "UID:test",
            "DTSTART:20261201T090000Z",
            "DTEND:20261201T100000Z",
            "RRULE:FREQ=DAILY;COUNT=3",
            "SUMMARY:原文",
            "END:VEVENT",
            "END:VCALENDAR",
            "",
        ]
    )

    def row(
        id_: int,
        scope: OverlayScope,
        patch: dict[str, object],
        recurrence_id: str | None = None,
        range_start: datetime | None = None,
        kind: OverlayKind = OverlayKind.PATCH,
    ) -> OverlayRow:
        return OverlayRow(
            id=id_,
            collection_id=1,
            uid="test",
            resource_id=1,
            kind=kind,
            scope=scope,
            recurrence_id=recurrence_id,
            range_start=range_start,
            patch=patch,
            overlay_rev=id_,
        )

    result = original_overlay_fields(
        raw,
        "UTC",
        "20261202T090000Z",
        [
            row(1, OverlayScope.ALL, {"summary": "系列"}),
            row(2, OverlayScope.THIS, {"location": "教室", "tzid": "UTC"}, "20261202T090000Z"),
            row(
                3,
                OverlayScope.THIS_AND_FUTURE,
                {"description": "未来"},
                range_start=datetime(2026, 12, 2, 9, tzinfo=UTC),
            ),
            row(4, OverlayScope.THIS, {"status": "CANCELLED"}, "20261203T090000Z"),
            row(
                5,
                OverlayScope.THIS,
                {"summary": "ignored"},
                "20261202T090000Z",
                kind=OverlayKind.HIDE,
            ),
        ],
    )
    assert result["restorable_fields"] == {
        "this": ["location", "tzid"],
        "this_and_future": ["description"],
        "all": ["description", "location", "status", "summary", "tzid"],
    }
