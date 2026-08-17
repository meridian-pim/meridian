"""dav.* 与 auth.* 运行时配置。"""

from __future__ import annotations

from dataclasses import dataclass

from meridian.core.settings_registry import (
    OnChange,
    SettingDescriptor,
    SettingType,
    SettingValues,
    register,
)

DAV_DESCRIPTORS: tuple[SettingDescriptor, ...] = (
    SettingDescriptor(
        key="dav.max_resource_size",
        type=SettingType.INT,
        default=10485760,
        minimum=1024,
        maximum=268435456,
        description="单个 DAV 资源的最大字节数",
        notes="反向代理的 body 上限仍须手工对齐",
    ),
    SettingDescriptor(
        key="dav.debug_log",
        type=SettingType.BOOL,
        default=False,
        description="是否记录 DAV 请求调试日志",
        notes="生产必须关，请求体含日程与联系人全文",
    ),
    SettingDescriptor(
        key="dav.debug_log_retention_days",
        type=SettingType.INT,
        default=7,
        minimum=1,
        maximum=3650,
        description="DAV 调试日志保留天数",
        notes="表尚未建，Phase 9 才用",
    ),
)

AUTH_DESCRIPTORS: tuple[SettingDescriptor, ...] = (
    SettingDescriptor(
        key="auth.login_max_attempts",
        type=SettingType.INT,
        default=10,
        minimum=1,
        maximum=1000,
        on_change=OnChange.RESET_RATE_LIMITER,
        description="登录失败多少次后锁定",
        notes="改后会重置本进程限流器（需 apply）",
    ),
    SettingDescriptor(
        key="auth.login_lockout_seconds",
        type=SettingType.INT,
        default=900,
        minimum=1,
        maximum=86400,
        on_change=OnChange.RESET_RATE_LIMITER,
        description="登录锁定持续秒数",
        notes="改后会重置本进程限流器（需 apply）",
    ),
    SettingDescriptor(
        key="auth.rate_limit_per_minute",
        type=SettingType.INT,
        default=600,
        minimum=1,
        maximum=100000,
        on_change=OnChange.RESET_RATE_LIMITER,
        description="每个会话每分钟请求上限",
        notes="改后会重置本进程限流器（需 apply）",
    ),
    SettingDescriptor(
        key="auth.session_max_age",
        type=SettingType.INT,
        default=2592000,
        minimum=60,
        maximum=31536000,
        description="会话最长有效秒数",
        notes="已签发的会话仍按其原过期时间失效",
    ),
)

DESCRIPTORS: tuple[SettingDescriptor, ...] = (*DAV_DESCRIPTORS, *AUTH_DESCRIPTORS)


@dataclass(frozen=True, slots=True)
class DavSettings:
    max_resource_size: int
    debug_log: bool
    debug_log_retention_days: int

    @classmethod
    def from_values(cls, values: SettingValues) -> DavSettings:
        return cls(
            max_resource_size=values.integer("dav.max_resource_size"),
            debug_log=values.boolean("dav.debug_log"),
            debug_log_retention_days=values.integer("dav.debug_log_retention_days"),
        )


@dataclass(frozen=True, slots=True)
class AuthSettings:
    login_max_attempts: int
    login_lockout_seconds: int
    rate_limit_per_minute: int
    session_max_age: int

    @classmethod
    def from_values(cls, values: SettingValues) -> AuthSettings:
        return cls(
            login_max_attempts=values.integer("auth.login_max_attempts"),
            login_lockout_seconds=values.integer("auth.login_lockout_seconds"),
            rate_limit_per_minute=values.integer("auth.rate_limit_per_minute"),
            session_max_age=values.integer("auth.session_max_age"),
        )


for _descriptor in DESCRIPTORS:
    register(_descriptor)
