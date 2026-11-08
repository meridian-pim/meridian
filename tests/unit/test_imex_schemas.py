"""导入结果输出模型的 JSON 形状。"""

from __future__ import annotations

import pytest

from meridian.api.schemas.misc import ImportResultOut

pytestmark = pytest.mark.unit


def test_import_result_json() -> None:
    dumped = ImportResultOut(
        collection_id=1,
        created=1,
        skipped=0,
        overwritten=0,
        duplicated=0,
        failed=0,
        errors=[],
    ).model_dump(mode="json")
    assert dumped == {
        "collection_id": 1,
        "created": 1,
        "skipped": 0,
        "overwritten": 0,
        "duplicated": 0,
        "failed": 0,
        "errors": [],
        "truncated": False,
    }
