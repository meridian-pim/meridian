"""Process-local sliding-window rate limiter.

Shared by DAV Basic auth and REST session auth so lockouts apply across
both entry points. One uvicorn worker / asyncio event loop only.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from meridian.core.clock import get_clock
from meridian.core.errors import RateLimitedError


class AuthRateLimiter:
    """Process-local sliding windows for one uvicorn worker (asyncio).

    Keys are typically ``f"{username.lower()}|{ip}"`` or ``f"session|{user_id}"``.
    Timestamps come from ``get_clock().now()`` (aware UTC) so tests can freeze time.
    """

    def __init__(
        self,
        *,
        max_per_minute: int,
        max_failures: int,
        lockout_seconds: int,
    ) -> None:
        self._max_per_minute = max_per_minute
        self._max_failures = max_failures
        self._lockout_seconds = lockout_seconds
        self._attempts: dict[str, list[datetime]] = {}
        self._failures: dict[str, list[datetime]] = {}
        self._locked_until: dict[str, datetime] = {}

    def check(self, key: str) -> None:
        now = get_clock().now()
        locked_until = self._locked_until.get(key)
        if locked_until is not None:
            if now < locked_until:
                raise RateLimitedError("请求过于频繁")
            del self._locked_until[key]
        attempts = _prune(self._attempts.get(key, []), now, timedelta(seconds=60))
        if len(attempts) >= self._max_per_minute:
            raise RateLimitedError("请求过于频繁")
        attempts.append(now)
        self._attempts[key] = attempts

    def record_failure(self, key: str) -> None:
        now = get_clock().now()
        window = timedelta(seconds=self._lockout_seconds)
        failures = _prune(self._failures.get(key, []), now, window)
        failures.append(now)
        self._failures[key] = failures
        if len(failures) >= self._max_failures:
            self._locked_until[key] = now + window

    def record_success(self, key: str) -> None:
        self._failures.pop(key, None)
        self._locked_until.pop(key, None)

    def reconfigure(self, *, max_per_minute: int, max_failures: int, lockout_seconds: int) -> None:
        """Update thresholds in place; does not clear attempt or lockout state."""
        self._max_per_minute = max_per_minute
        self._max_failures = max_failures
        self._lockout_seconds = lockout_seconds


_limiter: AuthRateLimiter | None = None


def get_limiter(
    *,
    max_per_minute: int,
    max_failures: int,
    lockout_seconds: int,
) -> AuthRateLimiter:
    """Lazy process-wide singleton. Tests may call ``reset_limiter()``.

    Changing thresholds is picked up on the next call without rebuilding the
    singleton. ``reset_limiter()`` still clears lock state.
    """
    global _limiter
    if _limiter is None:
        _limiter = AuthRateLimiter(
            max_per_minute=max_per_minute,
            max_failures=max_failures,
            lockout_seconds=lockout_seconds,
        )
    else:
        _limiter.reconfigure(
            max_per_minute=max_per_minute,
            max_failures=max_failures,
            lockout_seconds=lockout_seconds,
        )
    return _limiter


def reset_limiter() -> None:
    global _limiter
    _limiter = None


def _prune(stamps: list[datetime], now: datetime, window: timedelta) -> list[datetime]:
    cutoff = now - window
    return [stamp for stamp in stamps if stamp > cutoff]
