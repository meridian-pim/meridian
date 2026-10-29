"""提醒设置 API 输入与输出模型。"""

from __future__ import annotations

from pydantic import BaseModel, Field


class ReminderVariableOut(BaseModel):
    """提醒模板变量的公开说明。"""

    name: str
    description: str


class ReminderProviderOut(BaseModel):
    """提醒提供商配置与描述。"""

    id: str
    name: str
    description: str
    enabled: bool


class ReminderTypeOut(BaseModel):
    """提醒类型配置、模板和变量。"""

    id: str
    name: str
    description: str
    enabled: bool
    title_template: str
    body_template: str
    variables: list[ReminderVariableOut]
    provider_ids: list[str]


class ReminderSettingsOut(BaseModel):
    """当前用户的提醒配置。"""

    providers: list[ReminderProviderOut]
    types: list[ReminderTypeOut]


class ReminderProviderSettingIn(BaseModel):
    """用户对单个提醒提供商的启用设置。"""

    id: str = Field(min_length=1, max_length=120)
    enabled: bool | None = None


class ReminderTypeSettingIn(BaseModel):
    """用户对单个提醒类型的启用、模板和路由设置。"""

    id: str = Field(min_length=1, max_length=120)
    enabled: bool | None = None
    title_template: str | None = Field(default=None, max_length=4_096)
    body_template: str | None = Field(default=None, max_length=4_096)
    provider_ids: list[str] | None = None


class ReminderSettingsIn(BaseModel):
    """提醒配置增量；省略字段不会清除既有设置。"""

    providers: list[ReminderProviderSettingIn] = Field(default_factory=list)
    types: list[ReminderTypeSettingIn] = Field(default_factory=list)
