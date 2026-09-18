"""REST 共用错误响应、分页与类型别名。"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

_ERROR_SCHEMA = {
    "type": "object",
    "properties": {
        "error": {
            "type": "object",
            "properties": {
                "code": {"type": "string"},
                "message": {"type": "string"},
                "detail": {"type": "object"},
            },
            "required": ["code", "message", "detail"],
        }
    },
    "required": ["error"],
}

COMMON_ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    400: {
        "description": "非法请求（invalid_payload / unknown_setting）",
        "content": {
            "application/json": {
                "schema": _ERROR_SCHEMA,
                "example": {
                    "error": {
                        "code": "invalid_payload",
                        "message": "没有可更新的字段",
                        "detail": {},
                    }
                },
            }
        },
    },
    401: {
        "description": "未登录或凭据无效",
        "content": {
            "application/json": {
                "schema": _ERROR_SCHEMA,
                "example": {
                    "error": {"code": "authentication_failed", "message": "未登录", "detail": {}}
                },
            }
        },
    },
    404: {
        "description": "资源不存在",
        "content": {
            "application/json": {
                "schema": _ERROR_SCHEMA,
                "example": {"error": {"code": "not_found", "message": "资源不存在", "detail": {}}},
            }
        },
    },
    412: {
        "description": "If-Match 不匹配",
        "content": {
            "application/json": {
                "schema": _ERROR_SCHEMA,
                "example": {
                    "error": {
                        "code": "precondition_failed",
                        "message": "etag 不匹配",
                        "detail": {},
                    }
                },
            }
        },
    },
    429: {
        "description": "请求过频或登录锁定",
        "content": {
            "application/json": {
                "schema": _ERROR_SCHEMA,
                "example": {
                    "error": {"code": "rate_limited", "message": "请求过于频繁", "detail": {}}
                },
            }
        },
    },
}


class PageOut[T](BaseModel):
    """游标分页信封。

    ``response_model`` 一定要参数化（``PageOut[EventOccurrenceOut]``），否则
    ``items`` 在 OpenAPI 里退化成 ``array``，生成的 TS 类型是 ``unknown[]``。
    """

    items: list[T]
    next_cursor: str | None = None


type RecurrenceScopeIn = Literal["this", "this_and_future", "all"]
type JsonTemporal = date | datetime | str
type TimeTypeIn = Literal["date", "floating", "zoned", "utc"]


class ResourceWriteOut(BaseModel):
    id: int | str
    href: str
    etag: str
    uid: str | None = None
    collection_id: int


class OverlayClearIn(BaseModel):
    """清除覆盖层。空对象；禁止未知字段。"""

    model_config = ConfigDict(extra="forbid")
