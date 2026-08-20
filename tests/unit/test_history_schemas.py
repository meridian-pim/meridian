"""历史版本输出模型的 JSON 形状。"""

from __future__ import annotations

import pytest

from meridian.api.schemas.misc import (
    HistoryDiffHunkOut,
    HistoryIcalParsedOut,
    HistoryVersionDetailOut,
    HistoryVersionOut,
    ResourceAckOut,
)

pytestmark = pytest.mark.unit


def test_history_list_item_omits_parsed_and_diff() -> None:
    dumped = HistoryVersionOut.model_validate(
        {
            "version": 2,
            "change_type": "update",
            "source": "rest",
            "actor_type": "user",
            "actor_id": 1,
            "client_info": None,
            "etag": '"abc"',
            "restored_from": None,
            "created_at": "2026-08-19T01:00:00+08:00",
            "raw_data": "BEGIN:VCALENDAR\nEND:VCALENDAR",
        }
    ).model_dump(mode="json")
    assert dumped["version"] == 2
    assert dumped["change_type"] == "update"
    assert dumped["source"] == "rest"
    assert dumped["actor_type"] == "user"
    assert dumped["actor_id"] == 1
    assert dumped["client_info"] is None
    assert dumped["restored_from"] is None
    assert "parsed" not in dumped
    assert "diff" not in dumped


def test_history_detail_includes_parsed_union_and_diff() -> None:
    dumped = HistoryVersionDetailOut(
        version=3,
        change_type="update",
        source="import",
        actor_type="user",
        actor_id=None,
        parsed=HistoryIcalParsedOut(
            uid="evt@test",
            component_type="VEVENT",
            summary="AMC",
            categories=["study"],
        ),
        diff=[HistoryDiffHunkOut(path="SUMMARY", old="old", new="AMC")],
    ).model_dump(mode="json")
    assert dumped["parsed"]["uid"] == "evt@test"
    assert dumped["parsed"]["component_type"] == "VEVENT"
    assert dumped["parsed"]["rrule"] is None
    assert dumped["diff"] == [{"path": "SUMMARY", "old": "old", "new": "AMC"}]


def test_restore_ack_json_matches_current_envelope() -> None:
    dumped = ResourceAckOut(id=9, href="abc.ics", etag='"x"', uid="u@test").model_dump(mode="json")
    assert dumped == {"id": 9, "href": "abc.ics", "etag": '"x"', "uid": "u@test"}
