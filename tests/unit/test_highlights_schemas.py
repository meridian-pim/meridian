"""Highlights 输出模型。"""

from __future__ import annotations

import pytest

from meridian.api.schemas.common import PageOut
from meridian.api.schemas.misc import HighlightOccurrenceOut

pytestmark = pytest.mark.unit


def test_highlight_occurrence_json() -> None:
    dumped = HighlightOccurrenceOut(
        resource_id=8,
        collection_id=3,
        recurrence_id="20260817",
        instance_start="2026-08-17T00:00:00+08:00",
        instance_end="2026-08-18T00:00:00+08:00",
        tags=["birthday"],
    ).model_dump(mode="json")
    assert dumped == {
        "resource_id": 8,
        "collection_id": 3,
        "recurrence_id": "20260817",
        "instance_start": "2026-08-17T00:00:00+08:00",
        "instance_end": "2026-08-18T00:00:00+08:00",
        "tags": ["birthday"],
    }


def test_highlight_page_cursor() -> None:
    page = PageOut[HighlightOccurrenceOut](items=[], next_cursor="abc")
    assert page.model_dump(mode="json") == {"items": [], "next_cursor": "abc"}
