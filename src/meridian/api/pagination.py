"""游标分页：``?limit=&cursor=`` → ``next_cursor``。"""

from __future__ import annotations

import base64
import json
from typing import Any

from meridian.core.errors import InvalidPayloadError

DEFAULT_LIMIT = 50
MAX_LIMIT = 200


def clamp_limit(limit: int | None) -> int:
    if limit is None:
        return DEFAULT_LIMIT
    if limit < 1:
        raise InvalidPayloadError("limit 必须为正整数", limit=limit)
    return min(limit, MAX_LIMIT)


def encode_cursor(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str | None) -> dict[str, Any] | None:
    if cursor is None or cursor == "":
        return None
    padding = "=" * (-len(cursor) % 4)
    try:
        raw = base64.urlsafe_b64decode(cursor + padding)
        payload = json.loads(raw)
    except (ValueError, json.JSONDecodeError) as exc:
        raise InvalidPayloadError("非法 cursor") from exc
    if not isinstance(payload, dict):
        raise InvalidPayloadError("非法 cursor")
    return payload
