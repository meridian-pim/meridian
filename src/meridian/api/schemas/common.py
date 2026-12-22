"""REST 共用错误响应、分页与类型别名。"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict


class OverlayOriginalOut(BaseModel):
    """原始日历实例可对比的字段。"""

    summary: str | None
    description: str | None
    location: str | None
    start: str | None
    end: str | None
    due: str | None
    status: str | None
    etag: str
    current_text: dict[str, str | None]
    available_scopes: list[Literal["this", "this_and_future", "all"]]
    restorable_fields: dict[str, list[str]]


class HiddenOverlayOut(BaseModel):
    """当前用户的一个隐藏窗口；来源已删除时资源字段为空。"""

    id: int
    uid: str
    resource_id: int | None
    component_type: Literal["VEVENT", "VTODO"] | None
    can_restore: bool
    summary: str | None
    recurrence_id: str | None
    scope: Literal["all", "this", "this_and_future"]
    range_start: datetime | None
    collection_id: int
    collection_name: str
    collection_color: str | None


class HiddenOverlaysOut(BaseModel):
    """当前用户的隐藏窗口列表。"""

    items: list[HiddenOverlayOut]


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
    """清除覆盖层；不传 scope 时保留原有整 UID 清除行为。"""

    model_config = ConfigDict(extra="forbid")
    scope: RecurrenceScopeIn | None = None
    recurrence_id: str | None = None
    fields: list[str] | None = None


class OverlayUndoOut(BaseModel):
    """恢复成功后返回短期撤销令牌。"""

    undo_token: str


class OverlayUndoIn(BaseModel):
    """短期撤销覆盖层恢复。"""

    model_config = ConfigDict(extra="forbid")
    undo_token: str
