"""进程内限流器：锁定、onset 审计、窗口内合并。"""

from __future__ import annotations

from datetime import timedelta

import pytest

from meridian.core.clock import FrozenClock, reset_clock, set_clock
from meridian.core.errors import RateLimitedError
from meridian.core.rate_limit import AuthRateLimiter

pytestmark = pytest.mark.unit


def test_lockout_onset_is_once_per_window(frozen_clock: FrozenClock) -> None:
    previous = set_clock(frozen_clock)
    try:
        limiter = AuthRateLimiter(max_per_minute=100, max_failures=2, lockout_seconds=60)
        key = "alice|1.2.3.4"
        limiter.record_failure(key)
        limiter.record_failure(key)
        with pytest.raises(RateLimitedError) as first:
            limiter.check(key)
        assert first.value.onset_identity == key
        assert first.value.onset_reason == "lockout"
        assert first.value.onset_until is not None
        with pytest.raises(RateLimitedError) as second:
            limiter.check(key)
        assert second.value.onset_identity is None
        locks = limiter.locked_identities()
        assert len(locks) == 1
        assert locks[0][0] == key
        frozen_clock.advance(timedelta(seconds=61))
        limiter.check(key)
        assert limiter.locked_identities() == []
    finally:
        set_clock(previous)
        reset_clock()


def test_per_minute_onset_is_once_per_window(frozen_clock: FrozenClock) -> None:
    previous = set_clock(frozen_clock)
    try:
        limiter = AuthRateLimiter(max_per_minute=2, max_failures=10, lockout_seconds=60)
        key = "rest|9.9.9.9"
        limiter.check(key)
        limiter.check(key)
        with pytest.raises(RateLimitedError) as first:
            limiter.check(key)
        assert first.value.onset_reason == "rate"
        assert first.value.onset_identity == key
        with pytest.raises(RateLimitedError) as second:
            limiter.check(key)
        assert second.value.onset_identity is None
        assert limiter.locked_identities() == []
    finally:
        set_clock(previous)
        reset_clock()
