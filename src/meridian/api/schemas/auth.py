"""认证 REST pydantic 模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator

from meridian.domain.users.service import (
    MIN_PASSWORD_LENGTH,
    CalendarOverlapMode,
    LocalePreference,
)


class SyncWindow(BaseModel):
    """离线下载窗口，分别配置过去和未来的天数。"""

    model_config = ConfigDict(extra="forbid")
    before: int = Field(ge=0, le=365)
    after: int = Field(ge=0, le=365)


class SyncSettings(BaseModel):
    """跨设备保存的离线页面与数据下载偏好。"""

    model_config = ConfigDict(extra="forbid")
    page_cache: bool = False
    data_cache: bool = False
    events: SyncWindow = Field(default_factory=lambda: SyncWindow(before=3, after=5))
    tasks: SyncWindow = Field(default_factory=lambda: SyncWindow(before=3, after=5))
    time_records: SyncWindow = Field(default_factory=lambda: SyncWindow(before=3, after=5))
    event_details: SyncWindow = Field(default_factory=lambda: SyncWindow(before=1, after=2))
    task_details: SyncWindow = Field(default_factory=lambda: SyncWindow(before=1, after=2))
    contact_details: bool = False

    @model_validator(mode="after")
    def validate_cache_dependency(self) -> Self:
        """数据缓存依赖页面缓存，以保证离线时能打开界面。"""
        if self.data_cache and not self.page_cache:
            raise ValueError("启用数据缓存前必须启用页面缓存")
        return self


class SyncSettingsUpdate(SyncSettings):
    """替换整份同步设置；旧客户端省略新加入的字段时沿用默认值。"""

    page_cache: bool
    data_cache: bool
    events: SyncWindow
    tasks: SyncWindow
    time_records: SyncWindow = Field(default_factory=lambda: SyncWindow(before=3, after=5))
    event_details: SyncWindow
    task_details: SyncWindow
    contact_details: bool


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
    sync_settings: SyncSettings = Field(default_factory=SyncSettings)


class LoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=255, examples=["loong"])
    password: str = Field(min_length=1, max_length=1024, examples=["secret"])


class AuthSessionOut(BaseModel):
    user: UserOut
    csrf_token: str


class PersonalCredential(BaseModel):
    """保留旧数字 ID，另以无损十进制公开编号标识记录，不使用任何密钥材料。"""

    id: int
    key_version: int = 1

    @computed_field  # type: ignore[prop-decorator]
    @property
    def public_id(self) -> str:
        """独立数据库序号，不足四位补零。"""
        return f"{self.id:04d}"


class MyDavCredentialOut(PersonalCredential):
    """当前用户 DAV 应用密码的安全元数据。"""

    label: str
    display_id: str
    created_at: datetime
    last_used_at: datetime | None
    last_user_agent: str | None
    expires_at: datetime | None
    revoked_at: datetime | None
    show_original: bool


class MyDavCredentialCreatedOut(MyDavCredentialOut):
    """DAV 应用密码签发响应；password 只返回一次。"""

    password: str


class MyMcpTokenOut(PersonalCredential):
    """当前用户 MCP Token 的安全元数据。"""

    scopes: list[str]
    scope_version: int = 1
    legacy: bool = False

    label: str
    prefix: str
    created_at: datetime
    last_used_at: datetime | None
    expires_at: datetime | None
    revoked_at: datetime | None
    show_original: bool


class MyMcpTokenCreatedOut(MyMcpTokenOut):
    """MCP Token 签发响应；token 只返回一次。"""

    token: str


class MyWidgetTokenOut(PersonalCredential):
    """当前用户 Widget Token 的安全元数据。"""

    label: str
    prefix: str
    allowed_cidrs: str
    created_at: datetime
    last_used_at: datetime | None
    expires_at: datetime | None
    revoked_at: datetime | None


class MyWidgetTokenCreatedOut(MyWidgetTokenOut):
    """Widget Token 签发响应；token 只返回一次。"""

    token: str


class MyPluginApiTokenOut(PersonalCredential):
    """当前用户插件 API Token 的安全元数据。"""

    label: str
    prefix: str
    scopes: list[str]
    created_at: datetime
    expires_at: datetime | None
    last_used_at: datetime | None
    revoked_at: datetime | None
    last_used_ip: str | None = None
    last_used_user_agent: str | None = None
    last_used_route: str | None = None


class MyPluginApiTokenCreatedOut(MyPluginApiTokenOut):
    """插件 API Token 签发响应；token 只返回一次。"""

    token: str


class MyPluginApiTokenUsageOut(BaseModel):
    """本人令牌一次已授权调用的元数据。"""

    created_at: datetime
    ip: str | None
    user_agent: str | None
    route: str


class MyPluginApiTokenUsageListOut(BaseModel):
    """本人令牌的最近调用。"""

    items: list[MyPluginApiTokenUsageOut]


class MyPluginApiPermissionsOut(BaseModel):
    """可授予本人 Token 的宿主权限和已启用插件权限。"""

    items: list[MyPluginApiPermissionOut]


class MyPluginApiPermissionOut(BaseModel):
    """当前用户可选的一项插件 API 权限。"""

    plugin_id: str
    key: str
    scope: str
    title: str
    description: str


class MyCredentialCreateIn(BaseModel):
    """创建当前用户访问凭据的通用元数据。"""

    model_config = ConfigDict(extra="forbid")
    label: str = Field(min_length=1, max_length=120)
    expires_at: datetime | None = None
    show_original: bool = False


class MyMcpTokenCreateIn(MyCredentialCreateIn):
    """旧网页省略 scopes 时只授予固定的旧版功能。"""

    scopes: list[str] = Field(default_factory=list, max_length=200)


class McpScopesIn(BaseModel):
    """本人明确替换权限，空数组表示关闭全部。"""

    model_config = ConfigDict(extra="forbid", strict=True)
    scopes: list[str] = Field(max_length=200)
    scope_version: int = Field(ge=1, le=2**53 - 1)


class MyWidgetTokenCreateIn(BaseModel):
    """创建当前用户 Widget Token 的元数据。"""

    model_config = ConfigDict(extra="forbid")
    label: str = Field(min_length=1, max_length=120)
    expires_at: datetime | None = None
    allowed_cidrs: str = Field(default="", max_length=2048)


class MyPluginApiTokenCreateIn(BaseModel):
    """创建当前用户插件 API Token 的元数据。"""

    model_config = ConfigDict(extra="forbid")
    label: str = Field(min_length=1, max_length=120)
    expires_at: datetime | None = None
    scopes: list[str] = Field(min_length=1, max_length=100)


class MyCredentialPatchIn(BaseModel):
    """更新当前用户凭据允许调整的展示选项。"""

    model_config = ConfigDict(extra="forbid")
    show_original: bool


class MeUpdateIn(BaseModel):
    """部分更新当前用户。省略 = 保持；``email`` 空串或 null = 清除。"""

    model_config = ConfigDict(extra="forbid")
    sync_settings: SyncSettingsUpdate | None = Field(
        default=None, description="完整替换同步设置，必须提供全部字段。"
    )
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
