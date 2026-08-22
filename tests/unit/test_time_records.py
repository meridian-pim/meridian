"""工时 sidecar：#tag 解析。"""

from __future__ import annotations

import pytest

from meridian.domain.time_records.service import tags_from_description

pytestmark = pytest.mark.unit


def test_tags_from_description_order_and_dedupe() -> None:
    assert tags_from_description("write #code #docs #code") == ["code", "docs"]
    assert tags_from_description("#work/coding leftover") == ["work/coding"]
    assert tags_from_description("email#notag") == []
    assert tags_from_description("") == []
