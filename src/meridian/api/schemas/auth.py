"""认证 REST pydantic 模型。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from meridian.domain.users.service import (
    MIN_PASSWORD_LENGTH,
    CalendarOverlapMode,
    LocalePreference,
)


class UserOut(BaseModel):
    id: int
    username: str
    display_name: str
    email: str | None
    is_admin: bool
    default_tzid: str
    week_start: int
    calendar_overlap_mode: CalendarOverlapMode
    locale_preference: LocalePreference
    time_reminder_lead_minutes: int


class LoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=255, examples=["loong"])
    password: str = Field(min_length=1, max_length=1024, examples=["secret"])


class AuthSessionOut(BaseModel):
    user: UserOut
    csrf_token: str


class MeUpdateIn(BaseModel):
    """部分更新当前用户。省略 = 保持；``email`` 空串或 null = 清除。"""

    model_config = ConfigDict(extra="forbid")
    display_name: str | None = Field(default=None, max_length=255)
    email: str | None = None  # omit = keep; empty string / null = clear
    default_tzid: str | None = Field(default=None, max_length=64)
    week_start: int | None = Field(
        default=None,
        description="ISO 周起始：1=周一 … 7=周日。与 users.week_start 列一致。",
    )
    calendar_overlap_mode: CalendarOverlapMode | None = Field(
        default=None,
        description="日历重叠显示模式，随当前用户资料跨设备同步。",
    )
    locale_preference: LocalePreference | None = Field(
        default=None,
        description="界面语言偏好：auto 跟随浏览器，也可固定为简体中文或英语。",
    )
    time_reminder_lead_minutes: int | None = Field(
        default=None,
        ge=0,
        le=1440,
        description="关联事件计划结束前提醒的分钟数。0=只在超时后提醒。",
    )


class ChangePasswordIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=1024)
