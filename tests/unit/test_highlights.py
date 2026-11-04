"""Highlights 日期、UID 与文案规则。"""

from __future__ import annotations

from datetime import date

import pytest

from meridian.core.ids import is_valid_href, slugify
from meridian.db.types import GeneratedKind
from meridian.domain.highlights.rules import (
    PLACEHOLDER_YEAR,
    DateInput,
    HighlightTarget,
    build_targets,
    highlight_href,
    highlight_uid,
    observed_date,
    window_years,
)

pytestmark = pytest.mark.unit

TODAY = date(2026, 8, 17)
CONTACT_UID = "contact-alice"


def _targets(
    dates: list[DateInput],
    *,
    display_name: str = "Alice",
    tag_names: tuple[str, ...] = (),
    past_years: int = 1,
    future_years: int = 5,
    contact_uid: str = CONTACT_UID,
) -> tuple[HighlightTarget, ...]:
    return build_targets(
        contact_uid=contact_uid,
        display_name=display_name,
        dates=dates,
        tag_names=tag_names,
        today=TODAY,
        past_years=past_years,
        future_years=future_years,
    )


def _by_year(targets: tuple[HighlightTarget, ...], year: int) -> HighlightTarget:
    matched = [item for item in targets if item.year == year]
    assert len(matched) == 1
    return matched[0]


def test_window_years_default_1_and_5() -> None:
    years = window_years(today=TODAY, past_years=1, future_years=5)
    assert years == tuple(range(2025, 2032))


def test_window_years_0_and_2() -> None:
    years = window_years(today=TODAY, past_years=0, future_years=2)
    assert years == (2026, 2027, 2028)


def test_uid_href_determinism() -> None:
    uid = highlight_uid(kind="birthday", contact_uid=CONTACT_UID, year=2025)
    assert uid == f"birthday-{CONTACT_UID}-2025"
    href = highlight_href(uid)
    assert href == highlight_href(uid)
    assert href.endswith(".ics")
    assert len(href) == 36
    assert href[:32].isalnum()
    assert set(href[:32]) <= set("0123456789abcdef")
    assert is_valid_href(href)
    other = highlight_href(highlight_uid(kind="birthday", contact_uid=CONTACT_UID, year=2026))
    assert other != href


def test_birthday_with_year_ages_do_not_rewrite() -> None:
    targets = _targets(
        [DateInput(kind="birthday", label=None, year=2010, month=3, day=15)],
    )
    event_2025 = _by_year(targets, 2025)
    event_2026 = _by_year(targets, 2026)
    assert event_2025.uid == f"birthday-{CONTACT_UID}-2025"
    assert event_2025.summary == "Alice 生日 [15周年]"
    assert event_2025.description == (
        "Alice的生日，日期为 2025-03-15。\n出生年份：2010 年。\n本次为 15周年。"
    )
    assert event_2026.uid == f"birthday-{CONTACT_UID}-2026"
    assert event_2026.summary == "Alice 生日 [16周年]"
    assert event_2026.description == (
        "Alice的生日，日期为 2026-03-15。\n出生年份：2010 年。\n本次为 16周年。"
    )
    assert event_2025.summary not in event_2026.summary
    assert event_2026.uid != event_2025.uid


def test_no_year_birthday_one_per_window_year() -> None:
    targets = _targets(
        [DateInput(kind="birthday", label=None, year=None, month=6, day=20)],
    )
    years = window_years(today=TODAY, past_years=1, future_years=5)
    assert tuple(item.year for item in targets) == years
    for item in targets:
        assert item.summary == "Alice 生日"
        assert "岁" not in item.summary
        assert item.description == f"Alice的生日，日期为 {item.day.isoformat()}。"
        assert item.day == date(item.year, 6, 20)
        assert item.uid == f"birthday-{CONTACT_UID}-{item.year}"


def test_feb29_leap_and_nonleap() -> None:
    assert observed_date(month=2, day=29, year=2024) == date(2024, 2, 29)
    assert observed_date(month=2, day=29, year=2026) == date(2026, 2, 28)
    targets = _targets(
        [DateInput(kind="birthday", label=None, year=2000, month=2, day=29)],
        past_years=2,
        future_years=0,
    )
    leap = _by_year(targets, 2024)
    nonleap = _by_year(targets, 2026)
    assert leap.day == date(2024, 2, 29)
    assert leap.description == (
        "Alice的生日，日期为 2024-02-29。\n出生年份：2000 年。\n本次为 24周年。"
    )
    assert "实际日期为 2 月 29 日" not in leap.description
    assert nonleap.day == date(2026, 2, 28)
    assert "出生年份：2000 年" in nonleap.description
    assert "实际日期为 2 月 29 日" in nonleap.description
    assert nonleap.description == (
        "Alice的生日，日期为 2026-02-28。\n出生年份：2000 年。"
        "\n本次为 26周年。\n实际日期为 2 月 29 日"
    )


def test_custom_label_slug() -> None:
    chinese = highlight_uid(
        kind="custom",
        contact_uid=CONTACT_UID,
        year=2026,
        label="结婚纪念日",
    )
    assert slugify("结婚纪念日", fallback="date") == "date"
    assert chinese == f"customdate-{CONTACT_UID}-date-2026"
    english = highlight_uid(
        kind="custom",
        contact_uid=CONTACT_UID,
        year=2026,
        label="Wedding Day",
    )
    assert slugify("Wedding Day", fallback="date") == "wedding-day"
    assert english == f"customdate-{CONTACT_UID}-wedding-day-2026"
    empty = highlight_uid(kind="custom", contact_uid=CONTACT_UID, year=2026, label=None)
    assert empty == f"customdate-{CONTACT_UID}-date-2026"


def test_categories_tags_then_type() -> None:
    targets = _targets(
        [DateInput(kind="birthday", label=None, year=2010, month=1, day=1)],
        tag_names=("family", "work"),
        past_years=0,
        future_years=0,
    )
    assert targets[0].categories == ("family", "work", "Birthday")
    tagged = _targets(
        [DateInput(kind="birthday", label=None, year=2010, month=1, day=1)],
        tag_names=("family", "Birthday", "work"),
        past_years=0,
        future_years=0,
    )
    assert tagged[0].categories == ("family", "Birthday", "work")


def test_custom_kind_maps_to_custom_date() -> None:
    targets = _targets(
        [DateInput(kind="custom", label="签证", year=2020, month=4, day=1)],
        past_years=0,
        future_years=0,
    )
    assert targets[0].generated_kind == GeneratedKind.CUSTOM_DATE
    assert targets[0].generated_kind == "custom_date"
    assert targets[0].categories == ("Important Date",)


def test_skip_years_before_origin() -> None:
    targets = _targets(
        [DateInput(kind="birthday", label=None, year=2026, month=9, day=1)],
    )
    years = tuple(item.year for item in targets)
    assert 2025 not in years
    assert years[0] == 2026
    assert _by_year(targets, 2026).summary == "Alice 生日"
    anniversary = _targets(
        [DateInput(kind="anniversary", label=None, year=2026, month=9, day=2)],
        past_years=1,
        future_years=0,
    )
    assert tuple(item.year for item in anniversary) == (2026,)
    assert anniversary[0].summary == "Alice 纪念日"


def test_placeholder_year_not_used_as_age() -> None:
    assert PLACEHOLDER_YEAR == 1604
    targets = _targets(
        [DateInput(kind="birthday", label=None, year=None, month=6, day=20)],
    )
    assert targets
    for item in targets:
        assert item.year != PLACEHOLDER_YEAR
        assert item.day.year != PLACEHOLDER_YEAR
        assert str(PLACEHOLDER_YEAR) not in item.summary
        assert "岁" not in item.summary
        assert item.description == f"Alice的生日，日期为 {item.day.isoformat()}。"


def test_unknown_kind_skipped() -> None:
    targets = _targets(
        [
            DateInput(kind="lunar", label=None, year=2010, month=1, day=1),
            DateInput(kind="birthday", label=None, year=2010, month=1, day=2),
        ],
        past_years=0,
        future_years=0,
    )
    assert len(targets) == 1
    assert targets[0].uid.startswith("birthday-")


def test_custom_copy_nth_year_and_fallbacks() -> None:
    with_year = _targets(
        [DateInput(kind="custom", label="签证到期", year=2026, month=5, day=1)],
        past_years=0,
        future_years=1,
    )
    assert _by_year(with_year, 2026).summary == "Alice 签证到期"
    assert _by_year(with_year, 2027).summary == "Alice 签证到期 [1周年]"
    assert _by_year(with_year, 2026).description == (
        "Alice的签证到期，日期为 2026-05-01。\n起始年份：2026 年。"
    )
    no_year = _targets(
        [DateInput(kind="custom", label=None, year=None, month=5, day=1)],
        past_years=0,
        future_years=0,
        display_name="",
    )
    assert no_year[0].summary == "联系人 重要日期"
    anniversary = _targets(
        [DateInput(kind="anniversary", label=None, year=None, month=5, day=2)],
        past_years=0,
        future_years=0,
        display_name="",
    )
    assert anniversary[0].summary == "联系人 纪念日"
