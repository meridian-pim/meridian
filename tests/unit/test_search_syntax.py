"""搜索框紧凑语法解析。"""

from __future__ import annotations

from datetime import date

import pytest

from meridian.domain.search.syntax import parse_search_syntax

pytestmark = pytest.mark.unit


def test_empty_and_whitespace() -> None:
    empty = parse_search_syntax(None)
    assert empty.query is None
    assert empty.tags_any == ()
    assert empty.after is None
    assert empty.before is None
    assert empty.status is None
    blank = parse_search_syntax("   ")
    assert blank.query is None
    assert blank.tags_any == ()


def test_bare_words_become_query() -> None:
    parsed = parse_search_syntax("  考试  作业 ")
    assert parsed.query == "考试 作业"
    assert parsed.tags_any == ()
    assert parsed.status is None


def test_quoted_phrase_kept_with_quotes() -> None:
    parsed = parse_search_syntax('"exact phrase" extra')
    assert parsed.query == '"exact phrase" extra'


def test_unclosed_quote_is_literal() -> None:
    parsed = parse_search_syntax('hello "still open')
    assert parsed.query == 'hello "still open'
    assert parsed.tags_any == ()


def test_escaped_quote_inside_phrase() -> None:
    parsed = parse_search_syntax(r'"foo \"bar\""')
    assert parsed.query == r'"foo \"bar\""'


def test_hash_tags_accumulate_and_normalize() -> None:
    parsed = parse_search_syntax("#EXAM #exam #amc-10 #数学")
    assert parsed.tags_any == ("exam", "amc-10", "数学")
    assert parsed.query is None


def test_quoted_hash_is_not_a_tag() -> None:
    parsed = parse_search_syntax('"#exam" leftover')
    assert parsed.tags_any == ()
    assert parsed.query == '"#exam" leftover'


def test_hash_without_name_is_literal() -> None:
    parsed = parse_search_syntax("# leftover")
    assert parsed.tags_any == ()
    assert parsed.query is not None
    assert "#" in parsed.query


def test_after_and_before_iso_dates() -> None:
    parsed = parse_search_syntax("after:2026-09-01 before:2026-10-01")
    assert parsed.after == date(2026, 9, 1)
    assert parsed.before == date(2026, 10, 1)
    assert parsed.query is None


def test_date_allows_whitespace_after_colon() -> None:
    parsed = parse_search_syntax("after: 2026-09-01 before: 2026-10-01")
    assert parsed.after == date(2026, 9, 1)
    assert parsed.before == date(2026, 10, 1)


def test_quoted_date_value() -> None:
    parsed = parse_search_syntax('before:"2026-09-01"')
    assert parsed.before == date(2026, 9, 1)
    assert parsed.query is None


def test_malformed_dates_become_literal() -> None:
    parsed = parse_search_syntax("before:not-a-date after:2026-13-01 before:2026-9-1")
    assert parsed.after is None
    assert parsed.before is None
    assert parsed.query == "before:not-a-date after:2026-13-01 before:2026-9-1"


def test_invalid_calendar_date_is_literal() -> None:
    parsed = parse_search_syntax("after:2026-02-30")
    assert parsed.after is None
    assert parsed.query == "after:2026-02-30"


def test_datetime_value_is_literal() -> None:
    parsed = parse_search_syntax("before:2026-09-01T00:00:00")
    assert parsed.before is None
    assert parsed.query == "before:2026-09-01T00:00:00"


def test_is_done_and_is_todo() -> None:
    assert parse_search_syntax("is:done").status == "COMPLETED"
    assert parse_search_syntax("is:TODO").status == "NEEDS-ACTION"
    assert parse_search_syntax("IS:Done").status == "COMPLETED"


def test_unknown_is_filter_is_literal() -> None:
    parsed = parse_search_syntax("is:completed is:cancelled")
    assert parsed.status is None
    assert parsed.query == "is:completed is:cancelled"


def test_unknown_prefix_is_literal() -> None:
    parsed = parse_search_syntax("foo:bar calendar:work")
    assert parsed.query == "foo:bar calendar:work"
    assert parsed.tags_any == ()
    assert parsed.after is None
    assert parsed.status is None


def test_duplicate_filters_last_wins() -> None:
    parsed = parse_search_syntax("is:todo is:done after:2026-01-01 after:2026-02-01")
    assert parsed.status == "COMPLETED"
    assert parsed.after == date(2026, 2, 1)


def test_mixed_syntax_keeps_full_text() -> None:
    parsed = parse_search_syntax(
        '作业 #exam after:2026-09-01 is:todo "linear algebra" before:2026-10-01'
    )
    assert parsed.tags_any == ("exam",)
    assert parsed.after == date(2026, 9, 1)
    assert parsed.before == date(2026, 10, 1)
    assert parsed.status == "NEEDS-ACTION"
    assert parsed.query == '作业 "linear algebra"'


def test_prefix_at_end_without_value_is_literal() -> None:
    parsed = parse_search_syntax("hello before:")
    assert parsed.before is None
    assert parsed.query is not None
    assert "before" in parsed.query


def test_tag_and_words_together() -> None:
    parsed = parse_search_syntax("#study 明天 AMC")
    assert parsed.tags_any == ("study",)
    assert parsed.query == "明天 AMC"


def test_case_insensitive_date_prefix() -> None:
    parsed = parse_search_syntax("BEFORE:2026-09-01 AFTER:2026-08-01")
    assert parsed.before == date(2026, 9, 1)
    assert parsed.after == date(2026, 8, 1)
