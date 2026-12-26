"""事件 REST 响应模型：JSON 形状与 OpenAPI 组件。"""

from __future__ import annotations

import pytest

from meridian.api.schemas.events import (
    EventOccurrenceOut,
    EventOut,
    RecurrenceSplitOut,
)
from meridian.api.v1._serializers import put_result_body, write_result_body
from meridian.core.errors import InvalidPayloadError
from meridian.domain.events.schemas import SplitResult
from meridian.domain.resources.schemas import PutResult

pytestmark = pytest.mark.unit


def _put(uid: str = "evt-1") -> PutResult:
    return PutResult(
        resource_id=11,
        href="ab12.ics",
        etag='"etag-1"',
        sync_seq=3,
        created=True,
        idempotent=False,
        uid=uid,
        component_type="VEVENT",
    )


def test_put_result_body_matches_resource_write_json() -> None:
    body = put_result_body(_put(), 9)
    assert body.model_dump() == {
        "id": 11,
        "href": "ab12.ics",
        "etag": '"etag-1"',
        "uid": "evt-1",
        "collection_id": 9,
    }


def test_write_result_body_split_nests_resource_write() -> None:
    original = _put("series")
    created = PutResult(
        resource_id=12,
        href="cd34.ics",
        etag='"etag-2"',
        sync_seq=4,
        created=True,
        idempotent=False,
        uid="split",
        component_type="VEVENT",
    )
    body = write_result_body(SplitResult(original=original, created=created), 9)
    assert isinstance(body, RecurrenceSplitOut)
    assert body.model_dump() == {
        "original": {
            "id": 11,
            "href": "ab12.ics",
            "etag": '"etag-1"',
            "uid": "series",
            "collection_id": 9,
        },
        "created": {
            "id": 12,
            "href": "cd34.ics",
            "etag": '"etag-2"',
            "uid": "split",
            "collection_id": 9,
        },
    }


def test_event_occurrence_out_roundtrip_json() -> None:
    item = EventOccurrenceOut.model_validate(
        {
            "id": 1,
            "uid": "u1",
            "collection_id": 2,
            "recurrence_id": None,
            "instance_start": "2026-09-07T01:00:00+00:00",
            "instance_end": "2026-09-07T02:00:00+00:00",
            "summary": "Homework",
            "status": None,
            "tags": ["study"],
            "etag": '"e"',
            "location": "Library",
            "time_type": "zoned",
            "is_all_day": False,
            "tzid": "Asia/Shanghai",
            "is_recurring": False,
            "has_alarms": True,
            "due": None,
            "priority": None,
            "percent_complete": None,
            "collection_name": "Calendar",
            "collection_color": "#112233",
        }
    )
    dumped = item.model_dump()
    assert dumped["location"] == "Library"
    assert dumped["time_type"] == "zoned"
    assert dumped["has_alarms"] is True
    assert dumped["due"] is None
    assert dumped["overlay"] == "none"
    assert dumped["overlay_hidden"] is False
    assert list(dumped) == [
        "id",
        "uid",
        "collection_id",
        "recurrence_id",
        "instance_start",
        "instance_end",
        "summary",
        "status",
        "tags",
        "etag",
        "location",
        "time_type",
        "is_all_day",
        "tzid",
        "is_recurring",
        "has_alarms",
        "due",
        "priority",
        "percent_complete",
        "collection_name",
        "collection_color",
        "overlay",
        "overlay_hidden",
    ]


def test_event_occurrence_rejects_unknown_time_type() -> None:
    with pytest.raises((InvalidPayloadError, ValueError)):
        EventOccurrenceOut.model_validate(
            {
                "id": 1,
                "uid": None,
                "collection_id": 2,
                "recurrence_id": None,
                "instance_start": "2026-09-07T01:00:00+00:00",
                "instance_end": "2026-09-07T02:00:00+00:00",
                "summary": None,
                "status": None,
                "tags": [],
                "etag": None,
                "location": None,
                "time_type": "bogus",
                "is_all_day": False,
                "tzid": None,
                "is_recurring": False,
                "has_alarms": False,
                "due": None,
                "priority": None,
                "percent_complete": None,
                "collection_name": None,
                "collection_color": None,
            }
        )


def test_event_out_alarm_complexity_is_closed() -> None:
    schema = EventOut.model_json_schema()
    alarm = schema["$defs"]["AlarmComplexityOut"]
    assert alarm["enum"] == ["none", "simple", "complex"]
    assert schema["properties"]["component_type"]["const"] == "VEVENT"
    assert schema["$defs"]["TimeTypeIn"]["enum"] == ["date", "floating", "zoned", "utc"]
    assert "raw_data" in schema["properties"]


def test_events_openapi_uses_named_occurrence_schema() -> None:
    from meridian.main import create_app

    spec = create_app().openapi()
    listed = spec["paths"]["/api/v1/events"]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"]
    detail = spec["paths"]["/api/v1/events/{resource_id}"]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"]
    created = spec["paths"]["/api/v1/events"]["post"]["responses"]["201"]["content"][
        "application/json"
    ]["schema"]
    schemas = spec["components"]["schemas"]
    assert listed.get("$ref") != "#/components/schemas/PageOut"
    assert "EventOccurrenceOut" in schemas
    occ = schemas["EventOccurrenceOut"]
    assert occ["properties"]["location"]["anyOf"]
    assert occ["properties"]["time_type"]["anyOf"]
    assert occ["properties"]["has_alarms"]["type"] == "boolean"
    assert detail == {"$ref": "#/components/schemas/EventOut"}
    assert created == {"$ref": "#/components/schemas/ResourceWriteOut"}
    event_out = schemas["EventOut"]
    assert event_out["properties"]["alarm_complexity"] == {
        "$ref": "#/components/schemas/AlarmComplexityOut"
    }
    assert schemas["AlarmComplexityOut"]["enum"] == ["none", "simple", "complex"]
    page_ref = listed["$ref"].rsplit("/", 1)[-1]
    page = schemas[page_ref]
    items = page["properties"]["items"]
    assert items["items"] == {"$ref": "#/components/schemas/EventOccurrenceOut"}
    occ_id = occ["properties"]["id"]
    assert "overlay" in occ["properties"]
    assert occ["properties"]["overlay"]["default"] == "none"
    assert "overlay_hidden" in occ["properties"]
    write_id = schemas["ResourceWriteOut"]["properties"]["id"]
    assert "anyOf" in occ_id or occ_id.get("type") in {None, "integer", "string"}
    assert "anyOf" in write_id or write_id.get("type") in {None, "integer", "string"}
    clear = spec["paths"]["/api/v1/events/{resource_id}/overlay/clear"]["post"]
    assert "204" in clear["responses"]
    assert clear["responses"]["204"]["description"]


def test_put_result_body_overlay_add_uses_uid_string() -> None:
    body = put_result_body(
        PutResult(
            resource_id=0,
            href="uid:added-1",
            etag='"view"',
            sync_seq=None,
            created=True,
            idempotent=False,
            uid="added-1",
            component_type="VEVENT",
        ),
        9,
    )
    assert body.model_dump() == {
        "id": "uid:added-1",
        "href": "uid:added-1",
        "etag": '"view"',
        "uid": "added-1",
        "collection_id": 9,
    }


def test_event_occurrence_accepts_uid_string_id() -> None:
    item = EventOccurrenceOut.model_validate(
        {
            "id": "uid:added-1",
            "uid": "added-1",
            "collection_id": 2,
            "recurrence_id": None,
            "instance_start": "2026-09-07T01:00:00+00:00",
            "instance_end": "2026-09-07T02:00:00+00:00",
            "summary": "Added",
            "status": None,
            "tags": [],
            "etag": '"v"',
            "location": None,
            "time_type": "zoned",
            "is_all_day": False,
            "tzid": "Asia/Shanghai",
            "is_recurring": False,
            "has_alarms": False,
            "due": None,
            "priority": None,
            "percent_complete": None,
            "collection_name": "School",
            "collection_color": None,
            "overlay": "add",
            "overlay_hidden": False,
        }
    )
    assert item.id == "uid:added-1"
    assert item.overlay == "add"


@pytest.mark.parametrize(
    ("value", "expected"),
    [("0", 0), ("9", 9), ("²", None), ("９", None), ("10", None), ("", None), (None, None)],
)
def test_exception_priority_ignores_invalid_values(value: str | None, expected: int | None) -> None:
    from meridian.domain.events.service import _ical_int

    assert _ical_int(value) == expected
