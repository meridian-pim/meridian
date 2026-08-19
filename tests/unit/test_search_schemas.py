"""搜索命中 extra 只包含有值的键。"""

from __future__ import annotations

import pytest

from meridian.api.schemas.misc import SearchHitOut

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
