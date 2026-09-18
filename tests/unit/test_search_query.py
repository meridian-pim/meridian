"""搜索参数归一化与权重常量。"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from meridian.core.errors import InvalidPayloadError
from meridian.domain.search.schemas import (
    CONTACT_RECENCY,
    KIND_CONTACT,
    KIND_EVENT,
    KIND_TASK,
    SEARCH_KINDS,
    TYPE_WEIGHT,
    W_FTS,
    W_RECENCY,
    W_TRGM,
    W_TYPE,
    SearchHit,
    SearchQuery,
    build_search_query,
    cursor_payload,
    like_contains,
    parse_search_cursor,
    phone_suffix_from_query,
    resolve_kinds,
)
from meridian.domain.tags.schemas import normalize_tag_name

pytestmark = pytest.mark.unit

_NOW = datetime(2026, 8, 17, 2, 45, tzinfo=ZoneInfo("UTC"))


def _query(
    *,
    query: str | None = None,
    kinds: set[str] | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    tags_any: list[str] | None = None,
    tags_all: list[str] | None = None,
    source: str | None = None,
    limit: int = 20,
    cursor: dict[str, object] | None = None,
    priority: int | None = None,
    priority_min: int | None = None,
    priority_max: int | None = None,
) -> SearchQuery:
    return build_search_query(
        user_id=1,
        query=query,
        kinds=kinds,
        start=start,
        end=end,
        calendars=None,
        addressbooks=None,
        tags_any=tags_any,
        tags_all=tags_all,
        tags_not=None,
        status=None,
        priority=priority,
        priority_min=priority_min,
        priority_max=priority_max,
        source=source,
        limit=limit,
        cursor=cursor,
        now=_NOW,
        phone_suffix_digits=8,
    )


def test_resolve_kinds_defaults_and_rejects_unknown() -> None:
    assert resolve_kinds(None) == SEARCH_KINDS
    assert resolve_kinds(set()) == SEARCH_KINDS
    assert resolve_kinds({KIND_EVENT, KIND_TASK}) == frozenset({KIND_EVENT, KIND_TASK})
    with pytest.raises(InvalidPayloadError, match="kinds"):
        resolve_kinds({"note"})


def test_like_contains_escapes_wildcards() -> None:
    assert like_contains("a%b_c\\d") == r"%a\%b\_c\\d%"


def test_phone_suffix_from_digit_query() -> None:
    assert phone_suffix_from_query("87654321", suffix_digits=8) == "87654321"
    assert phone_suffix_from_query("+1 (555) 8765-4321", suffix_digits=8) == "87654321"
    assert phone_suffix_from_query("考试", suffix_digits=8) is None
    assert phone_suffix_from_query("1234567", suffix_digits=8) is None


def test_tag_names_normalized_and_source_validated() -> None:
    built = _query(tags_any=["EXAM", " exam "], tags_all=["STUDY"], source="local")
    assert built.tags_any == ("exam",)
    assert built.tags_all == ("study",)
    assert built.source == "local"
    assert normalize_tag_name("AMC 10") == "amc-10"
    with pytest.raises(InvalidPayloadError, match="source"):
        _query(source="imap")


def test_cursor_roundtrip_and_reject() -> None:
    hit = SearchHit(
        kind=KIND_EVENT,
        resource_id=9,
        collection_id=1,
        uid="x",
        summary="s",
        snippet=None,
        score=1.25,
        instance_start=None,
    )
    payload = cursor_payload(hit)
    parsed = parse_search_cursor(payload)
    assert parsed == (1.25, 9, "event")
    assert parse_search_cursor(None) is None
    with pytest.raises(InvalidPayloadError, match="cursor"):
        parse_search_cursor({"score": "x", "resource_id": 1})
    with pytest.raises(InvalidPayloadError, match="cursor"):
        parse_search_cursor({"score": 1.0, "resource_id": True})


def test_scoring_weights_match_formula() -> None:
    assert (W_FTS, W_TRGM, W_RECENCY, W_TYPE) == (1.0, 0.8, 0.3, 0.1)
    assert TYPE_WEIGHT[KIND_EVENT] == 1.0
    assert TYPE_WEIGHT[KIND_TASK] == 0.9
    assert TYPE_WEIGHT[KIND_CONTACT] == 0.8
    assert CONTACT_RECENCY == 0.5


def test_time_range_and_limit_validation() -> None:
    start = datetime(2026, 8, 24, tzinfo=ZoneInfo("Asia/Shanghai"))
    end = datetime(2026, 8, 31, tzinfo=ZoneInfo("Asia/Shanghai"))
    built = _query(query="  考试  ", start=start, end=end)
    assert built.query == "考试"
    assert built.has_time_range is True
    with pytest.raises(InvalidPayloadError, match="start"):
        _query(start=end, end=start)
    with pytest.raises(InvalidPayloadError, match="aware"):
        _query(start=datetime(2026, 8, 24, 0, 0, 0))  # noqa: DTZ001
    with pytest.raises(InvalidPayloadError, match="limit"):
        _query(limit=0)
    with pytest.raises(InvalidPayloadError, match="kinds"):
        _query(kinds={"journal"})


def test_priority_min_max_passthrough() -> None:
    high = _query(priority_min=1, priority_max=4)
    assert high.priority_min == 1
    assert high.priority_max == 4
    none = _query(priority_min=0, priority_max=0)
    assert (none.priority_min, none.priority_max) == (0, 0)
    empty = _query(priority_min=1, priority_max=0)
    assert empty.priority_min is not None
    assert empty.priority_max is not None
    assert empty.priority_min > empty.priority_max
