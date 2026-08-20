"""集合 REST pydantic 模型。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

type CollectionKind = Literal["calendar", "addressbook"]
type CollectionSourceType = Literal["local", "external", "generated"]
type CollectionComponent = Literal["VEVENT", "VTODO", "VJOURNAL", "VFREEBUSY", "VCARD"]


class CollectionOut(BaseModel):
    """日历或通讯录集合。``source_type`` 决定前端能否编辑。"""

    id: int
    type: CollectionKind
    slug: str
    name: str
    description: str | None
    color: str | None
    display_order: int
    source_type: CollectionSourceType
    supported_components: list[str]
    calendar_timezone: str | None
    writable: bool
    # 集合没有 etag：写操作不校验 If-Match，变更令牌是 sync_seq。
    # 这里曾有一个恒为 null 的 etag 字段，按 11-ui-design 第 11.4 节
    # 「ETag 从响应体的 etag 字段拿」照做会拼出 If-Match: null，故删掉。
    sync_seq: int
    dav_url: str
    compat_url: str
    resource_count: int


class CollectionCreateIn(BaseModel):
    """创建日历或通讯录。"""

    name: str = Field(min_length=1, max_length=255)
    color: str | None = None
    description: str | None = None
    supported_components: list[CollectionComponent] | None = None


class CollectionPatchIn(BaseModel):
    """部分更新集合显示属性。"""

    name: str | None = Field(default=None, min_length=1, max_length=255)
    color: str | None = None
    description: str | None = None
    display_order: int | None = None
    calendar_timezone: str | None = None
