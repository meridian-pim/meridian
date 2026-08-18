"""REST 路径 ``{id}``：数字主键，或 ``uid:`` 前缀。"""

from __future__ import annotations

from meridian.core.errors import InvalidPayloadError


def parse_resource_ref(value: str) -> tuple[str, int | str]:
    """返回 ``("id", int)`` 或 ``("uid", str)``。"""
    if value.startswith("uid:"):
        uid = value[4:].strip()
        if not uid:
            raise InvalidPayloadError("uid 不能为空")
        return ("uid", uid)
    try:
        parsed = int(value)
    except ValueError as exc:
        raise InvalidPayloadError("非法资源 id", id=value) from exc
    if parsed <= 0:
        raise InvalidPayloadError("非法资源 id", id=value)
    return ("id", parsed)
