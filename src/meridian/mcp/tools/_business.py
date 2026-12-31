"""业务工具共用的事务、时间范围及无损 ID 边界。"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from typing import Any

from meridian.core.clock import get_clock
from meridian.core.errors import InvalidPayloadError
from meridian.mcp.context import current_principal, mcp_session
from meridian.mcp.errors import wrap_domain
from meridian.mcp.timeparse import parse_optional_range


@asynccontextmanager
async def transaction() -> AsyncIterator[tuple[Any, int]]:
    """每次业务调用复用 MCP 事务及提交前复验。"""
    try:
        async with mcp_session() as session:
            yield session, current_principal().user_id
    except Exception as exc:
        wrap_domain(exc)


def number(value: str) -> int:
    """只接受十进制正整数文本，拒绝浮点、符号和超出 bigint 的值。"""
    if not (
        0 < len(value) <= 19
        and value.isascii()
        and value.isdecimal()
        and value[0] != "0"
        and int(value) < 2**63
    ):
        raise InvalidPayloadError("编号或版本无效")
    return int(value)


def optional_id(value: str | None) -> int | None:
    """显式 null 表示解除关联。"""
    return None if value is None else number(value)


def snapshot() -> dict[str, Any]:
    """返回查询时间和解释日期所用的账号时区。"""
    return {"as_of": get_clock().now().isoformat(), "timezone": current_principal().tzid}


def window(
    start: str, end: str | None, *, reference_day: date | None = None
) -> tuple[datetime, datetime]:
    """按账号时区解析左闭右开区间。统一到 UTC 再做跨日秒数运算。"""
    p = current_principal()
    left, right = parse_optional_range(
        start, end, p.tzid, week_start=p.week_start, reference_day=reference_day
    )
    if left is None or right is None or right.astimezone(UTC) <= left.astimezone(UTC):
        raise InvalidPayloadError("时间范围无效")
    return left.astimezone(UTC), right.astimezone(UTC)


def bounds(left: datetime, right: datetime) -> dict[str, Any]:
    """返回实际参与查询的边界。"""
    return {**snapshot(), "start": left.isoformat(), "end_exclusive": right.isoformat()}
