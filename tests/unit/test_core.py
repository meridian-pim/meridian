"""core 横切模块：密码、ID、时钟注入、配额异常。"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from meridian.core.clock import FrozenClock, get_clock, reset_clock, set_clock
from meridian.core.errors import QuotaExceededError
from meridian.core.ids import is_valid_href, is_valid_slug, new_href, new_uid, slugify
from meridian.core.passwords import hash_password, verify_password

pytestmark = pytest.mark.unit


def test_argon2id_hash_and_verify() -> None:
    hashed = hash_password("correct horse")
    assert hashed.startswith("$argon2id$")
    assert verify_password("correct horse", hashed)
    assert not verify_password("wrong", hashed)
    assert not verify_password("correct horse", "not-a-hash")


def test_empty_password_rejected() -> None:
    with pytest.raises(ValueError, match="密码"):
        hash_password("")


def test_uid_and_href_shapes() -> None:
    uid = new_uid()
    assert len(uid) == 36
    href = new_href()
    assert href.endswith(".ics")
    assert is_valid_href(href)
    vcf = new_href(addressbook=True)
    assert vcf.endswith(".vcf")
    assert is_valid_href(vcf)
    assert not is_valid_href("../x.ics")
    assert not is_valid_href("a/b.ics")
    assert not is_valid_href("noext")


def test_slug_generation_and_validation() -> None:
    assert slugify("My Calendar") == "my-calendar"
    assert is_valid_slug("calendar")
    assert is_valid_slug("external-school")
    assert not is_valid_slug("")
    assert not is_valid_slug("-leading")
    assert not is_valid_slug("Has Caps")
    assert slugify("日历") == "collection"


def test_set_clock_is_process_wide() -> None:
    frozen = FrozenClock(datetime(2026, 1, 1, tzinfo=ZoneInfo("UTC")))
    previous = set_clock(frozen)
    try:
        assert get_clock() is frozen
        assert get_clock().now().year == 2026
    finally:
        set_clock(previous)
        reset_clock()
    assert get_clock() is not frozen


def test_quota_exceeded_error_code() -> None:
    err = QuotaExceededError("超过配额", used=10, limit=5)
    assert err.code == "quota_exceeded"
    assert err.detail == {"used": 10, "limit": 5}
