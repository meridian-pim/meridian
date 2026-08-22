"""标签 REST 输出模型。"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from meridian.api.schemas.misc import TagCountsOut, TagOperationOut, TagOut, TagPatchIn

pytestmark = pytest.mark.unit


def test_tag_out_counts_are_fixed_keys() -> None:
    dumped = TagOut(
        name="study",
        display_name="STUDY",
        color=None,
        counts=TagCountsOut(event=1, task=0, contact=2),
    ).model_dump(mode="json")
    assert dumped == {
        "name": "study",
        "display_name": "STUDY",
        "color": None,
        "counts": {"event": 1, "task": 0, "contact": 2},
    }


def test_tag_patch_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        TagPatchIn.model_validate({"name": "x", "unknown": True})


def test_tag_operation_out_fields() -> None:
    dumped = TagOperationOut(id=9, state="pending", processed=0, total=0, error=None).model_dump(
        mode="json"
    )
    assert dumped == {
        "id": 9,
        "state": "pending",
        "processed": 0,
        "total": 0,
        "error": None,
    }
