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


def test_device_categories_preserve_unrelated_lines() -> None:
    """增减单个分类只接受能无损往返的属性。"""
    from meridian.db.models.tag import Tag
    from meridian.formats.fold import canonical_bytes
    from meridian.plugins.task_catalog import _category_patch

    tag = Tag(id=7, name="a,b", display_name="A,B")

    def raw(line: str) -> str:
        return canonical_bytes(
            "BEGIN:VCALENDAR\nBEGIN:VTODO\nUID:key\nSUMMARY:work #leave\nX-MIX;Foo=Bar:"
            + "字" * 90
            + "\n"
            + line
            + "\nEND:VTODO\nEND:VCALENDAR"
        ).decode()

    for line, before in [("", {}), ("CATEGORIES:One,Two\\;three", {"one": 1, "two;three": 2})]:
        result = _category_patch(raw(line), before, tag, True)
        assert result == raw((line + "," if line else "CATEGORIES:") + "A\\,B")
        assert result and _category_patch(result, {**before, "a,b": 7}, tag, False) == raw(line)
    for line in [
        "CATEGORIES:a,A",
        "CATEGORIES;LANGUAGE=en:A",
        "CATEGORIES:A\nCATEGORIES:B",
        "CATEGORIES:A,",
        "CATEGORIES:a",
    ]:
        assert (
            _category_patch(raw(line), {"a": 1} if line != "CATEGORIES:a" else {}, tag, True)
            is None
        )
