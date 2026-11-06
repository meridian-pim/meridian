"""外部日历源 REST pydantic 模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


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


class IcsImportUrlIn(BaseModel):
    """从 ICS URL 导入到已选或新建的本地日历。"""

    url: str = Field(min_length=1)
    collection_id: int | None = None
    create_collection_name: str | None = None
    on_conflict: Literal["skip", "overwrite", "duplicate"] = "skip"


class IcsSubscriptionCreateIn(BaseModel):
    """创建 ICS 周期订阅。"""

    name: str = Field(min_length=1)
    url: str = Field(min_length=1)
    collection_id: int | None = None
    create_collection_name: str | None = None
    sync_interval_seconds: int | None = Field(default=None, ge=1, le=2_147_483_647)
    on_conflict: Literal["skip", "overwrite", "duplicate"] = "skip"


class IcsSubscriptionPatchIn(BaseModel):
    """更新 ICS 订阅可写字段。"""

    name: str | None = None
    enabled: bool | None = None
    sync_interval_seconds: int | None = Field(default=None, ge=1, le=2_147_483_647)


class IcsSubscriptionOut(BaseModel):
    """安全摘要；url 不含完整路径、查询参数或令牌。"""

    id: int
    name: str
    url: str
    collection_id: int
    sync_interval_seconds: int
    enabled: bool
    last_sync_at: datetime | None
    last_success_at: datetime | None
    last_error: str | None
    consecutive_failures: int
    stopped: bool


class IcsSubscriptionListOut(BaseModel):
    """用户的 ICS 订阅列表。"""

    items: list[IcsSubscriptionOut]


class IcsUnsubscribeIn(BaseModel):
    """退订时是否删除来源管理的事件。"""

    delete_events: bool
