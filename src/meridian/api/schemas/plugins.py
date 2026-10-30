"""插件列表与设置 REST 模型。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, StrictInt

from meridian.api.schemas.admin import SettingScalar

type PluginOrigin = Literal["in-tree", "dir"]
type PluginSettingValue = SettingScalar | list[StrictInt]


class PluginSummaryOut(BaseModel):
    id: str
    name: str
    version: str
    origin: PluginOrigin
    enabled: bool
    has_user_settings: bool
    has_admin_settings: bool


class PluginListOut(BaseModel):
    items: list[PluginSummaryOut]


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
