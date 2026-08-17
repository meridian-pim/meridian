"""可注入时钟。

代码中禁止直接调用 ``datetime.now()`` / ``datetime.utcnow()``（ruff 的 DTZ 规则强制），
一律通过 Clock 取当前时间。理由有两个：

1. 时区语义必须显式 —— 全天事件与 floating 时间的处理对此极度敏感；
2. 测试需要冻结时间，重复日程展开窗口与保留策略否则无法验证。
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo


class Clock:
    """真实时钟。"""

    def now(self) -> datetime:
        """当前 UTC 时刻（aware）。"""
        return datetime.now(tz=ZoneInfo("UTC"))

    def now_in(self, tzid: str) -> datetime:
        """指定时区的当前时刻（aware）。"""
        return datetime.now(tz=ZoneInfo(tzid))

    def today_in(self, tzid: str) -> date:
        """指定时区的"今天"。

        Widget、Tasks 的 Today 视图、Important Dates 都必须用用户所在时区判断日期，
        用 UTC 会在一天的两端错位。
        """
        return self.now_in(tzid).date()


class FrozenClock(Clock):
    """测试用固定时钟。"""

    def __init__(self, instant: datetime) -> None:
        if instant.tzinfo is None:
            msg = "FrozenClock 需要 aware datetime"
            raise ValueError(msg)
        self._instant = instant

    def now(self) -> datetime:
        return self._instant.astimezone(ZoneInfo("UTC"))

    def now_in(self, tzid: str) -> datetime:
        return self._instant.astimezone(ZoneInfo(tzid))

    def advance(self, delta: timedelta) -> None:
        self._instant += delta


_clock: Clock = Clock()


def get_clock() -> Clock:
    return _clock


def set_clock(clock: Clock) -> Clock:
    """替换进程级时钟，返回原先的实例，便于测试结束后还原。"""
    global _clock
    previous = _clock
    _clock = clock
    return previous


def reset_clock() -> None:
    """恢复为真实时钟。"""
    global _clock
    _clock = Clock()
