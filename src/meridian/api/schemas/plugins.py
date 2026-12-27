"""插件列表与设置 REST 模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, StrictInt

from meridian.api.schemas.admin import SettingScalar

type PluginOrigin = Literal["in-tree", "dir"]
type PluginSettingValue = SettingScalar | list[StrictInt]


class PluginRunStateOut(BaseModel):
    """当前用户最近一次插件同步的安全摘要。"""

    last_attempt_at: datetime
    last_success_at: datetime | None
    error_code: str | None
    counts: dict[str, int] | None


class PluginSummaryOut(BaseModel):
    id: str
    name: str
    version: str
    origin: PluginOrigin
    enabled: bool
    has_user_settings: bool
    has_admin_settings: bool
    can_sync: bool = False
    forced: bool = False
    requires_authorization: bool = False
    can_run_admin: bool = False
    run_state: PluginRunStateOut | None = None


class RemovedPluginOut(BaseModel):
    """已移除代码但保留配置的插件。"""

    id: str
    name: str
    version: str


class PluginListOut(BaseModel):
    items: list[PluginSummaryOut]
    unavailable: dict[str, str] = Field(default_factory=dict)
    removed: list[RemovedPluginOut] = Field(default_factory=list)


class PluginEnabledPatchIn(BaseModel):
    enabled: bool


class PluginSettingOut(BaseModel):
    key: str
    value: PluginSettingValue | None
    default: PluginSettingValue | None
    type: str
    allowed_values: list[str] | None = None
    minimum: int | None = None
    maximum: int | None = None
    collection_kind: Literal["calendar", "addressbook"] | None = None
    collection_writable_only: bool = False
    visible_when_key: str | None = None
    visible_when_equals: SettingScalar | None = None
    description: str
    notes: str = ""
    overridden: bool
    secret: bool = False


class PluginSettingsOut(BaseModel):
    items: list[PluginSettingOut]


class PluginSettingWriteIn(BaseModel):
    key: str = Field(min_length=1)
    value: PluginSettingValue | None = None
    unset: bool = False


class PluginSettingsPatchIn(BaseModel):
    items: list[PluginSettingWriteIn] = Field(min_length=1)
