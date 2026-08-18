"""REST 共用 pydantic 模型。"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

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


class UserOut(BaseModel):
    id: int
    username: str
    display_name: str
    email: str | None
    is_admin: bool
    default_tzid: str
    week_start: int


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=255, examples=["loong"])
    password: str = Field(min_length=1, max_length=1024, examples=["secret"])


class AuthSessionOut(BaseModel):
    user: UserOut
    csrf_token: str


class PageOut(BaseModel):
    items: list[Any]
    next_cursor: str | None = None


class CollectionOut(BaseModel):
    id: int
    type: str
    slug: str
    name: str
    description: str | None
    color: str | None
    display_order: int
    source_type: str
    supported_components: list[str]
    calendar_timezone: str | None
    writable: bool
    etag: str | None = None
    sync_seq: int


class CollectionCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    color: str | None = None
    description: str | None = None
    supported_components: list[str] | None = None


class CollectionPatchIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    color: str | None = None
    description: str | None = None
    display_order: int | None = None
    calendar_timezone: str | None = None


class ContactValueIn(BaseModel):
    value: str
    label: str | None = None
    preferred: bool = False


class ContactAddressIn(BaseModel):
    label: str | None = None
    street: str | None = None
    locality: str | None = None
    region: str | None = None
    postal_code: str | None = None
    country: str | None = None
    formatted: str | None = None


class ContactDateIn(BaseModel):
    kind: str
    month: int
    day: int
    year: int | None = None
    label: str | None = None


class ContactFieldsIn(BaseModel):
    fn: str | None = None
    family_name: str | None = None
    given_name: str | None = None
    additional: str | None = None
    prefix: str | None = None
    suffix: str | None = None
    nickname: str | None = None
    organization: str | None = None
    job_title: str | None = None
    notes: str | None = None
    emails: list[ContactValueIn] | None = None
    phones: list[ContactValueIn] | None = None
    addresses: list[ContactAddressIn] | None = None
    dates: list[ContactDateIn] | None = None
    categories: list[str] | None = None
    tags: list[str] | None = None
    custom_fields: dict[str, str] | None = None
    uid: str | None = None


class ContactCreateIn(ContactFieldsIn):
    addressbook_id: int


class ContactPatchIn(ContactFieldsIn):
    """PATCH：未出现的字段保持不变；空列表清空 emails/phones 等。"""


class ContactWriteOut(BaseModel):
    id: int
    href: str
    etag: str
    uid: str | None = None


type RecurrenceScopeIn = Literal["this", "this_and_future", "all"]
type JsonTemporal = date | datetime | str
type TimeTypeIn = Literal["date", "floating", "zoned", "utc"]


class ResourceWriteOut(BaseModel):
    id: int
    href: str
    etag: str
    uid: str | None = None
    collection_id: int


class EventCreateIn(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "calendar_id": 1,
                    "summary": "AMC 数论练习 #study",
                    "dtstart": "2026-09-07T09:00:00+08:00",
                    "time_type": "zoned",
                    "dtend": "2026-09-07T10:00:00+08:00",
                    "tzid": "Asia/Shanghai",
                    "categories": ["study"],
                }
            ]
        }
    )
    calendar_id: int
    summary: str = Field(min_length=1)
    dtstart: JsonTemporal
    time_type: TimeTypeIn
    dtend: JsonTemporal | None = None
    tzid: str | None = None
    description: str | None = None
    location: str | None = None
    status: str | None = None
    classification: str | None = None
    rrule: str | None = None
    categories: list[str] = Field(default_factory=list)


class EventPatchIn(BaseModel):
    summary: str | None = None
    description: str | None = None
    location: str | None = None
    status: str | None = None
    classification: str | None = None
    time_type: TimeTypeIn | None = None
    dtstart: JsonTemporal | None = None
    dtend: JsonTemporal | None = None
    tzid: str | None = None
    rrule: str | None = None
    categories: list[str] | None = None
    scope: RecurrenceScopeIn = "all"
    recurrence_id: str | None = None


class TaskCreateIn(BaseModel):
    calendar_id: int
    summary: str = Field(min_length=1)
    time_type: TimeTypeIn | None = None
    dtstart: JsonTemporal | None = None
    due: JsonTemporal | None = None
    tzid: str | None = None
    description: str | None = None
    location: str | None = None
    status: str | None = None
    classification: str | None = None
    rrule: str | None = None
    categories: list[str] = Field(default_factory=list)
    percent_complete: int | None = Field(default=None, ge=0, le=100)
    completed: JsonTemporal | None = None
    priority: int | None = Field(default=None, ge=0, le=9)


class TaskPatchIn(BaseModel):
    summary: str | None = None
    description: str | None = None
    location: str | None = None
    status: str | None = None
    classification: str | None = None
    time_type: TimeTypeIn | None = None
    dtstart: JsonTemporal | None = None
    due: JsonTemporal | None = None
    tzid: str | None = None
    rrule: str | None = None
    categories: list[str] | None = None
    percent_complete: int | None = Field(default=None, ge=0, le=100)
    completed: JsonTemporal | None = None
    priority: int | None = Field(default=None, ge=0, le=9)
    scope: RecurrenceScopeIn = "all"
    recurrence_id: str | None = None


class ExternalSourceCreateIn(BaseModel):
    name: str
    base_url: str
    username: str | None = None
    password: str | None = None
    sync_interval_seconds: int | None = None


class ExternalSourcePatchIn(BaseModel):
    name: str | None = None
    base_url: str | None = None
    username: str | None = None
    password: str | None = None  # omit = keep; empty string = clear
    enabled: bool | None = None
    sync_interval_seconds: int | None = None


class ExternalSourceOut(BaseModel):
    id: int
    name: str
    kind: str
    base_url: str
    username: str | None
    sync_interval_seconds: int
    enabled: bool
    last_sync_at: datetime | None
    last_success_at: datetime | None
    last_error: str | None
    consecutive_failures: int
    stopped: bool


class ExternalCollectionOut(BaseModel):
    id: int
    remote_href: str
    remote_display_name: str | None
    local_collection_id: int | None
    enabled: bool
    last_sync_at: datetime | None
    last_error: str | None


class ExternalCollectionPatchIn(BaseModel):
    enabled: bool


class ConnectionTestIn(BaseModel):
    base_url: str
    username: str | None = None
    password: str | None = None


class DiscoveredCalendarOut(BaseModel):
    href: str
    display_name: str | None = None
    supports_sync_collection: bool


class ConnectionTestOut(BaseModel):
    ok: bool
    calendars: list[DiscoveredCalendarOut]
    error: str | None = None


class SyncEnqueueOut(BaseModel):
    queue_id: int
    job_name: str
    state: str
