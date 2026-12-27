"""目录插件的静态清单、版本协商和声明式设置。"""

from __future__ import annotations

import hashlib
import re
import tomllib
from importlib.metadata import distributions
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from meridian.core.errors import InvalidSettingError
from meridian.core.settings_registry import SettingDescriptor, SettingType, SettingValue
from meridian.domain.app_settings.redact import is_secret_setting_key
from meridian.plugins.context import PluginContext
from meridian.plugins.manifest import PLUGIN_ID_RE

SDK_VERSION = "2.0.0"
_VERSION = r"(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)"
_KEY = r"^[a-z][a-z0-9_]{0,47}$"


class SDKVersionError(ValueError):
    """可向管理员展示的兼容性错误，不包含插件配置值。"""


class _Item(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class _Setting(_Item):
    key: str = Field(pattern=_KEY)
    description: str = Field(min_length=1)
    default: str | bool | int = ""
    secret: bool = False
    scope: Literal["user", "admin", "global"] = "user"


class _Connection(_Item):
    name: str = Field(pattern=_KEY)
    description: str = Field(min_length=1)
    shared: bool = False


class _Route(_Item):
    name: str = Field(pattern=_KEY)
    description: str = Field(min_length=1)


class Declaration(_Item):
    """目录即插件身份，所有能力必须在执行 Python 之前声明。"""

    name: str = Field(min_length=1, max_length=128)
    version: str = Field(pattern="^" + _VERSION + "$")
    sdk: str
    scopes: list[Literal["global", "user", "admin"]] = Field(min_length=1)
    permissions: list[
        Literal[
            "tasks.read",
            "tasks.write",
            "tasks.delete",
            "events.read",
            "events.write",
            "events.delete",
        ]
    ] = []
    settings: list[_Setting] = []
    connections: list[_Connection] = []
    routes: list[_Route] = []
    interval: int | None = Field(default=None, ge=60, le=31536000)
    timeout: int = Field(default=30, ge=1, le=120)


def read_declaration(root: Path) -> Declaration:
    """解析稳定 SemVer 的闭开区间，检查宿主与独立环境中的 SDK。"""
    if not PLUGIN_ID_RE.fullmatch(root.name) or len(root.name) > 48:
        raise ValueError("非法插件标识")
    data = (root / "meridian.toml").read_bytes()
    if len(data) > 65536:
        raise ValueError("插件清单过大")
    item = Declaration.model_validate(tomllib.loads(data.decode()))
    version = re.fullmatch(rf">=({_VERSION}),\s*<({_VERSION})", item.sdk)
    if not version:
        raise ValueError("需要声明 SDK 下限与排他上限")
    low, current, high = (
        tuple(map(int, v.split("."))) for v in (version[1], SDK_VERSION, version[2])
    )
    if not low <= current < high:
        raise SDKVersionError(f"当前 SDK {SDK_VERSION} 不在声明的兼容范围内")
    if (
        not (root / "plugin.py").is_file()
        or not (root / ".venv/bin/python").is_file()
        or not (root / ".venv/pyvenv.cfg").is_file()
    ):
        raise ValueError("插件环境不完整")
    cfg = (root / ".venv/pyvenv.cfg").read_text()
    if not re.search(r"(?im)^include-system-site-packages[ \t]*=[ \t]*false[ \t]*$", cfg):
        raise SDKVersionError("请使用不继承系统包的独立虚拟环境")
    paths = [str(p) for p in (root / ".venv/lib").glob("python*/site-packages")]
    installed = [d.version for d in distributions(path=paths, name="meridian-sdk")]
    if installed != [SDK_VERSION]:
        raise SDKVersionError(f"请在插件独立环境安装 meridian-sdk {SDK_VERSION}")
    if len(set(item.scopes)) != len(item.scopes) or len(set(item.permissions)) != len(
        item.permissions
    ):
        raise ValueError("作用域或权限重复")
    if "user" not in item.scopes and (item.permissions or item.routes or item.connections):
        raise ValueError("个人能力需要用户作用域")
    if "global" in item.scopes and item.interval is None:
        raise ValueError("全局任务需要执行间隔")
    if len({c.name for c in item.connections}) != len(item.connections):
        raise ValueError("连接标识重复")
    return item


def grant_key(item: Declaration) -> str:
    """权限集合变化后需要用户重新授权。"""
    data = repr(
        (
            sorted(item.permissions),
            sorted(s.key for s in item.settings if s.scope == "user" and s.secret),
            sorted(r.name for r in item.routes),
            sorted((c.name, c.shared) for c in item.connections),
        )
    )
    return "sdk_grant_" + hashlib.sha256(data.encode()).hexdigest()[:20]


def _audience(value: SettingValue) -> None:
    if not isinstance(value, str) or not re.fullmatch(
        r"\*|[1-9][0-9]{0,17}(?:,[1-9][0-9]{0,17})*", value
    ):
        raise InvalidSettingError("使用 * 或逗号分隔的用户编号")


def register_settings(ctx: PluginContext, item: Declaration) -> None:
    """将宿主策略、连接槽和插件字段登记到现有设置表单。"""
    ctx.v2_scopes = frozenset(item.scopes)
    ctx.set_user_enabled_default(False)
    seen: set[str] = {"enabled"}

    def add(
        key: str,
        label: str,
        default: str | bool | int,
        *,
        admin: bool = False,
        secret: bool = False,
    ) -> None:
        if key in seen or (is_secret_setting_key(key) and not secret):
            raise ValueError("重复设置键或未声明敏感项")
        seen.add(key)
        if secret and default != "":
            raise ValueError("秘密默认值必须为空")
        kind = {str: SettingType.STR, int: SettingType.INT, bool: SettingType.BOOL}[type(default)]
        register = ctx.register_admin_setting if admin else ctx.register_user_setting
        register(
            SettingDescriptor(key=key, description=label, type=kind, default=default, secret=secret)
        )

    if "user" in item.scopes:
        ctx.register_admin_setting(
            SettingDescriptor(
                key="sdk_audience",
                type=SettingType.STR,
                default="*",
                description="可用用户（* 表示全部，或填写逗号分隔的用户编号）",
                validator=_audience,
            )
        )
        ctx.register_admin_setting(
            SettingDescriptor(
                key="sdk_policy",
                type=SettingType.STR,
                default="默认关闭",
                description="个人启用策略",
                choices=("默认关闭", "默认开启", "强制开启"),
            )
        )
        add(
            grant_key(item),
            "允许该插件使用下列个人配置并执行任务，可随时撤回。权限："
            + (
                ", ".join(
                    [
                        *item.permissions,
                        *(r.description for r in item.routes),
                        *(c.description for c in item.connections),
                    ]
                )
                or "个人配置"
            ),
            False,
        )
        if item.permissions:
            ctx.register_user_setting(
                SettingDescriptor(
                    key="sdk_calendar",
                    type=SettingType.COLLECTION,
                    collection_kind="calendar",
                    collection_writable_only=any(
                        p.endswith((".write", ".delete")) for p in item.permissions
                    ),
                    description="授权日历（" + ", ".join(item.permissions) + "）",
                    default=0,
                )
            )

    for setting in item.settings:
        if setting.key.startswith("sdk_") or setting.scope not in item.scopes:
            raise ValueError("设置名称或作用域不合法")
        add(
            setting.key,
            setting.description,
            setting.default,
            admin=setting.scope != "user",
            secret=setting.secret,
        )
    for conn in item.connections:
        prefix = f"sdk_{conn.name}_"
        add(prefix + "active", f"使用{conn.description}", False)
        for key, label in (("endpoint", "服务地址"), ("account", "账号"), ("credential", "凭据")):
            add(
                prefix + key,
                conn.description + " · " + label,
                "",
                admin=conn.shared,
                secret=key == "credential",
            )
