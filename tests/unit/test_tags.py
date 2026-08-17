"""#tag 语法解析。"""

from __future__ import annotations

import pytest

from meridian.domain.tags.schemas import extract_hashtags, normalize_tag_name, parse_categories

pytestmark = pytest.mark.unit


def test_trailing_hashtags_only() -> None:
    summary, tags = extract_hashtags("完成 AMC 数论练习 #study #AMC")
    assert summary == "完成 AMC 数论练习"
    assert tags == ["study", "AMC"]


def test_does_not_eat_inline_hash() -> None:
    summary, tags = extract_hashtags("议题 #1 号 讨论")
    assert summary == "议题 #1 号 讨论"
    assert tags == []


def test_normalize_and_categories() -> None:
    assert normalize_tag_name("  AMC 10 ") == "amc-10"
    refs = parse_categories(["STUDY", "study", "AMC10"])
    assert [ref.name for ref in refs] == ["study", "amc10"]
    assert refs[0].display_name == "STUDY"
