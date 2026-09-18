"""搜索命中 extra 只包含有值的键。"""

from __future__ import annotations

import pytest

from meridian.api.schemas.misc import PluginSearchHitOut, SearchHitOut, SearchOut

pytestmark = pytest.mark.unit


def test_search_hit_kind_and_extra_roundtrip() -> None:
    dumped = SearchHitOut.model_validate(
        {
            "kind": "event",
            "id": 3,
            "collection_id": 1,
            "uid": "u",
            "summary": "考试",
            "snippet": None,
            "score": 1.5,
            "instance_start": "2026-08-20T01:00:00+00:00",
            "extra": {"status": "CONFIRMED", "source_type": "local"},
        }
    ).model_dump(mode="json")
    assert dumped["kind"] == "event"
    assert dumped["snippet"] is None
    assert dumped["extra"] == {"status": "CONFIRMED", "source_type": "local"}
    assert "priority" not in dumped["extra"]
    assert dumped["overlay"] == "none"
    assert dumped["overlay_hidden"] is False


def test_search_hit_empty_extra_stays_empty_object() -> None:
    dumped = SearchHitOut.model_validate(
        {
            "kind": "task",
            "id": 1,
            "collection_id": 1,
            "score": 0.1,
            "extra": {},
        }
    ).model_dump(mode="json")
    assert dumped["extra"] == {}
    assert dumped["uid"] is None
    assert dumped["overlay"] == "none"


def test_search_hit_overlay_add_accepts_uid_id() -> None:
    dumped = SearchHitOut.model_validate(
        {
            "kind": "event",
            "id": "uid:added-1",
            "collection_id": 2,
            "uid": "added-1",
            "summary": "覆盖新增",
            "score": 0.4,
            "overlay": "add",
            "overlay_hidden": False,
        }
    ).model_dump(mode="json")
    assert dumped["id"] == "uid:added-1"
    assert dumped["overlay"] == "add"


def test_search_out_keeps_first_party_and_adds_plugin_hits() -> None:
    dumped = SearchOut.model_validate(
        {
            "events": [],
            "tasks": [],
            "contacts": [],
            "time_records": [],
            "items": [],
            "plugin_hits": [
                {
                    "plugin_id": "probe",
                    "kind": "plugin_probe_ping",
                    "id": "hit-1",
                    "title": "Ping",
                }
            ],
            "next_cursor": None,
        }
    ).model_dump(mode="json")
    assert dumped["events"] == []
    assert dumped["time_records"] == []
    assert dumped["plugin_hits"] == [
        {
            "plugin_id": "probe",
            "kind": "plugin_probe_ping",
            "id": "hit-1",
            "title": "Ping",
            "href": None,
            "snippet": None,
            "score": 0.0,
        }
    ]
    hit = PluginSearchHitOut.model_validate(dumped["plugin_hits"][0])
    assert hit.plugin_id == "probe"
