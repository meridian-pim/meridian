"""server.* / security.* / widget.* 运行时配置。"""

from __future__ import annotations

from dataclasses import dataclass

from meridian.core.settings_registry import (
    OnChange,
    SettingDescriptor,
    SettingType,
    SettingValues,
    register,
)

SERVER_DESCRIPTORS: tuple[SettingDescriptor, ...] = (
    SettingDescriptor(
        key="server.base_url",
        type=SettingType.STR,
        default="http://localhost:8000",
        description="对外访问地址（含协议，不带末尾斜杠）",
        notes="DAV 发现与 /version、/ready 的 base_url 读快照；下一请求即用新值",
    ),
    SettingDescriptor(
        key="server.dav_base_url",
        type=SettingType.STR,
        default="",
        description="DAV 对外基址；空则与 server.base_url 相同",
        notes="空字符串在组装快照时复制 base_url；仅 DAV 走独立域名或反代前缀时才需要单独设",
    ),
)

SECURITY_DESCRIPTORS: tuple[SettingDescriptor, ...] = (
    SettingDescriptor(
        key="security.require_https",
        type=SettingType.BOOL,
        default=False,
        description="是否要求 HTTPS（cookie 加 Secure，拒绝明文回退）",
        notes=(
            "生产应为 true。下一请求读到新值（进程内缓存最多 5 秒）。"
            "是否 HTTPS 看 ASGI scheme，不直接信客户端的 X-Forwarded-Proto；"
            "uvicorn 只对 FORWARDED_ALLOW_IPS 内的来源改写转发头。"
            "已签发的 cookie 不会自动改 Secure 标记"
        ),
    ),
)

WIDGET_DESCRIPTORS: tuple[SettingDescriptor, ...] = (
    SettingDescriptor(
        key="widget.frame_ancestors",
        type=SettingType.STR,
        default="'self'",
        description="/widget 允许被哪些来源 iframe 嵌入（CSP frame-ancestors）",
        notes="下一响应的 CSP 头即用新值",
    ),
    SettingDescriptor(
        key="widget.session_max_age",
        type=SettingType.INT,
        default=15552000,
        minimum=60,
        maximum=31536000,
        description="widget cookie 最长有效秒数",
        notes="已签发的 meridian_widget cookie 仍按其原过期时间失效",
    ),
    SettingDescriptor(
        key="widget.rate_limit_per_minute",
        type=SettingType.INT,
        default=300,
        minimum=1,
        maximum=100000,
        on_change=OnChange.RESET_RATE_LIMITER,
        description="每个 widget IP / token 每分钟请求上限",
        notes="下一请求读到新阈值。--apply 会重置本进程限流器",
    ),
)

DESCRIPTORS: tuple[SettingDescriptor, ...] = (
    *SERVER_DESCRIPTORS,
    *SECURITY_DESCRIPTORS,
    *WIDGET_DESCRIPTORS,
)


def _strip_trailing_slash(url: str) -> str:
    return url.rstrip("/")


@dataclass(frozen=True, slots=True)
class ServerSettings:
    base_url: str
    dav_base_url: str

    @classmethod
    def from_values(cls, values: SettingValues) -> ServerSettings:
        base_url = _strip_trailing_slash(values.text("server.base_url"))
        dav_base_url = _strip_trailing_slash(values.text("server.dav_base_url"))
        if not dav_base_url:
            dav_base_url = base_url
        return cls(base_url=base_url, dav_base_url=dav_base_url)


@dataclass(frozen=True, slots=True)
class SecuritySettings:
    require_https: bool

    @classmethod
    def from_values(cls, values: SettingValues) -> SecuritySettings:
        return cls(require_https=values.boolean("security.require_https"))


@dataclass(frozen=True, slots=True)
class WidgetSettings:
    frame_ancestors: str
    session_max_age: int
    rate_limit_per_minute: int

    @classmethod
    def from_values(cls, values: SettingValues) -> WidgetSettings:
        return cls(
            frame_ancestors=values.text("widget.frame_ancestors"),
            session_max_age=values.integer("widget.session_max_age"),
            rate_limit_per_minute=values.integer("widget.rate_limit_per_minute"),
        )


for _descriptor in DESCRIPTORS:
    register(_descriptor)
