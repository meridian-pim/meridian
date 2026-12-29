"""待办 REST 响应模型：JSON 形状与 OpenAPI 组件。"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from meridian.api.schemas.tasks import TaskOccurrenceOut, TaskOut
from meridian.api.v1._serializers import _task_instance_due

pytestmark = pytest.mark.unit


def test_task_occurrence_out_shares_event_occurrence_fields() -> None:
    item = TaskOccurrenceOut.model_validate(
        {
            "id": 4,
            "uid": "t1",
            "collection_id": 2,
            "recurrence_id": None,
            "instance_start": "2026-09-07T00:00:00+00:00",
            "instance_end": "2026-09-08T00:00:00+00:00",
            "summary": "Write homework",
            "status": "NEEDS-ACTION",
            "tags": [],
            "etag": '"e"',
            "location": None,
            "time_type": "date",
            "is_all_day": True,
            "tzid": None,
            "is_recurring": False,
            "has_alarms": True,
            "due": "2026-09-07T00:00:00+00:00",
            "priority": 5,
            "percent_complete": 0,
            "collection_name": "Calendar",
            "collection_color": None,
            "undated": False,
        }
    )
    dumped = item.model_dump()
    assert dumped["due"] == "2026-09-07T00:00:00+00:00"
    assert dumped["priority"] == 5
    assert dumped["percent_complete"] == 0
    assert dumped["has_alarms"] is True
    assert dumped["undated"] is False
    assert dumped["instance_start"] == "2026-09-07T00:00:00+00:00"


def test_task_occurrence_out_allows_null_instance_times() -> None:
    item = TaskOccurrenceOut.model_validate(
        {
            "id": 4,
            "uid": "t1",
            "collection_id": 2,
            "recurrence_id": None,
            "instance_start": None,
            "instance_end": None,
            "summary": "Inbox",
            "status": "NEEDS-ACTION",
            "tags": [],
            "etag": '"e"',
            "location": None,
            "time_type": "floating",
            "is_all_day": False,
            "tzid": None,
            "is_recurring": False,
            "has_alarms": False,
            "due": None,
            "priority": None,
            "percent_complete": 0,
            "collection_name": "Calendar",
            "collection_color": None,
            "undated": True,
        }
    )
    dumped = item.model_dump()
    assert dumped["instance_start"] is None
    assert dumped["instance_end"] is None
    assert dumped["undated"] is True
    assert dumped["due"] is None


def test_task_out_schema_marks_vtodo_and_alarm() -> None:
    schema = TaskOut.model_json_schema()
    assert schema["properties"]["component_type"]["const"] == "VTODO"
    assert schema["$defs"]["AlarmComplexityOut"]["enum"] == ["none", "simple", "complex"]
    assert "due" in schema["properties"]
    assert "percent_complete" in schema["properties"]
    assert "completed" in schema["properties"]
    assert "priority" in schema["properties"]
    assert "raw_data" in schema["properties"]


def test_tasks_openapi_uses_named_occurrence_schema() -> None:
    from meridian.main import create_app

    spec = create_app().openapi()
    listed = spec["paths"]["/api/v1/tasks"]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"]
    detail = spec["paths"]["/api/v1/tasks/{resource_id}"]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"]
    created = spec["paths"]["/api/v1/tasks"]["post"]["responses"]["201"]["content"][
        "application/json"
    ]["schema"]
    complete = spec["paths"]["/api/v1/tasks/{resource_id}/complete"]["post"]["responses"]["200"][
        "content"
    ]["application/json"]["schema"]
    schemas = spec["components"]["schemas"]
    assert listed.get("$ref") != "#/components/schemas/PageOut"
    assert "TaskOccurrenceOut" in schemas
    assert detail == {"$ref": "#/components/schemas/TaskOut"}
    assert created == {"$ref": "#/components/schemas/ResourceWriteOut"}
    page_ref = listed["$ref"].rsplit("/", 1)[-1]
    page = schemas[page_ref]
    items = page["properties"]["items"]
    assert items["items"] == {"$ref": "#/components/schemas/TaskOccurrenceOut"}
    task_out = schemas["TaskOut"]
    assert task_out["properties"]["alarm_complexity"] == {
        "$ref": "#/components/schemas/AlarmComplexityOut"
    }
    assert schemas["AlarmComplexityOut"]["enum"] == ["none", "simple", "complex"]
    assert "ResourceWriteOut" in schemas
    assert "RecurrenceSplitOut" in schemas
    assert complete == {"$ref": "#/components/schemas/CalendarWriteOut"}
    params = spec["paths"]["/api/v1/tasks"]["get"]["parameters"]
    priority = next(item for item in params if item["name"] == "priority")
    array_schema = next(
        option for option in priority["schema"]["anyOf"] if option.get("type") == "array"
    )
    assert array_schema["items"] == {"$ref": "#/components/schemas/PriorityBandIn"}
    assert schemas["PriorityBandIn"]["enum"] == ["high", "medium", "low", "none"]
    description = priority.get("description") or priority["schema"].get("description") or ""
    assert "none 匹配" in description
    task_occ = schemas["TaskOccurrenceOut"]
    event_occ = schemas["EventOccurrenceOut"]
    assert "undated" in task_occ["properties"]
    assert "undated" not in event_occ["properties"]
    assert "null" in _schema_types(task_occ["properties"]["instance_start"])
    assert "null" in _schema_types(task_occ["properties"]["instance_end"])
    assert "null" not in _schema_types(event_occ["properties"]["instance_start"])
    assert "null" not in _schema_types(event_occ["properties"]["instance_end"])
    clear = spec["paths"]["/api/v1/tasks/{resource_id}/overlay/clear"]["post"]
    assert "204" in clear["responses"]


def _schema_types(schema: dict[str, object]) -> set[str]:
    if "anyOf" in schema:
        options = schema["anyOf"]
        assert isinstance(options, list)
        return {str(item.get("type")) for item in options if isinstance(item, dict)}
    raw = schema.get("type")
    if isinstance(raw, list):
        return {str(item) for item in raw}
    if raw is None:
        return set()
    return {str(raw)}


def test_task_instance_due_respects_start_offset_and_explicit_override() -> None:
    """重复待办分别保留母件起止间隔和本次单独指定的截止时间。"""
    packed = {"dtstart_utc": datetime(2026, 8, 1, 9, tzinfo=UTC), "is_all_day": False}
    row = SimpleNamespace(
        component_type="VTODO",
        recurrence_id="20260819",
        instance_start=datetime(2026, 8, 19, 9, tzinfo=UTC),
        patch={},
    )
    due = datetime(2026, 8, 1, 17, tzinfo=UTC)
    assert _task_instance_due(row, packed, due, "UTC") == datetime(2026, 8, 19, 17, tzinfo=UTC)
    assert _task_instance_due(row, packed, None, "UTC") is None
    row.patch = {"due": due.isoformat()}
    assert _task_instance_due(row, packed, due, "UTC") == due

    row.patch = {}
    packed["is_all_day"] = True
    row.instance_start_local = datetime(2026, 3, 8, tzinfo=UTC).replace(tzinfo=None)
    assert _task_instance_due(
        row, packed, datetime(2026, 8, 2, 9, tzinfo=UTC), "America/New_York"
    ) == datetime(2026, 3, 9, 4, tzinfo=UTC)

    row.instance_start = None
    assert _task_instance_due(row, packed, due, "UTC") == due
