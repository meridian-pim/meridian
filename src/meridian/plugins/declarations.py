"""目录插件的静态清单、版本协商和声明式设置。"""

from __future__ import annotations

import hashlib
import re
import tomllib
from importlib.metadata import distributions
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

from meridian.core.errors import InvalidSettingError
from meridian.core.settings_registry import OnChange, SettingDescriptor, SettingType, SettingValue
from meridian.domain.app_settings.redact import is_secret_setting_key
from meridian.plugins.context import PluginContext
from meridian.plugins.manifest import PLUGIN_ID_RE

SDK_VERSION = "2.1.0"
_VERSION = r"(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)"
_KEY = r"^[a-z][a-z0-9_]{0,47}$"


class SDKVersionError(ValueError):
    """可向管理员展示的兼容性错误，不包含插件配置值。"""


class _Item(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class _Options(_Item):
    minimum: int | None = None
    maximum: int | None = None
    choices: list[str] | None = None
    notes: str = ""
    visible_when_key: str | None = None
    visible_when_equals: bool | None = None
    calendar: Literal["writable", "list"] | None = None
    http_url: bool = False
    bound_to: list[str] = []


class _Setting(_Options):
    key: str = Field(pattern=_KEY)
    description: str = Field(min_length=1)
    default: str | bool | int | list[int] = ""
    secret: bool = False
    scope: Literal["user", "admin", "global"] = "user"


class _Reminder(_Item):
    name: str = Field(pattern=_KEY)
    title: str = Field(min_length=1)
    description: str = Field(min_length=1)
    transport: Literal["worker", "sse"] = "worker"
    priorities: bool = False


class Snapshot(_Item):
    """声明完整同步流和历史 UID 命名空间。"""

    stream: str = Field(pattern=_KEY)
    prefix: str = Field(min_length=1, max_length=80)
    kind: Literal["tasks", "events"]


class _Connection(_Item):
    name: str = Field(pattern=_KEY)
    description: str = Field(min_length=1)
    shared: bool = False


class _Route(_Item):
    name: str = Field(pattern=_KEY)
    description: str = Field(min_length=1)


class ProjectPage(_Item):
    """声明由宿主渲染的业务页，版本独立于 Python 回调协议。"""

    version: Literal[1]
    title: str = Field(min_length=1, max_length=40, pattern=r"^[^\x00-\x1f<>]+$")
    capabilities: list[
        Literal[
            "projects.summary.read",
            "projects.detail.read",
            "projects.board.read",
            "projects.timeline.read",
            "projects.milestones.write",
            "projects.task_status.write",
        ]
    ] = Field(min_length=1, max_length=6)
    progress: Literal["leaves", "all"]
    sections: list[Literal["tasks", "events", "time"]] = Field(min_length=1, max_length=3)


def page_projects(value: object) -> list[int]:
    """解析个人设置中的项目白名单，空值不授权任何项目。"""
    if value == "":
        return []
    if not isinstance(value, str) or not re.fullmatch(
        r"[1-9][0-9]{0,15}(,[1-9][0-9]{0,15}){0,49}", value
    ):
        raise InvalidSettingError("请选择最多 50 个项目")
    ids = [int(part) for part in value.split(",")]
    if len(set(ids)) != len(ids) or max(ids) >= 2**53:
        raise InvalidSettingError("项目编号无效或重复")
    return ids


CATALOG_PERMISSIONS = {
    "catalog.projects.read": "读取勾选项目，并将已有待办读写范围扩展至所选日历内这些项目的普通待办",
    "catalog.projects.write": "新建根项目、绑定与改名，不移动目录（另需项目读取）",
    "catalog.tags.read": "读取本人勾选标签。配合待办读取可查看这些标签的关联",
    "catalog.tags.write": "新建、绑定和改名未使用标签，禁止合并（另需标签读取）",
    "catalog.tags.assign": "逐个增减已绑定普通待办的所选标签，更新 DAV 分类（另需待办读写及标签读取）",
    "catalog.projects.assign": "更改已绑定普通待办的项目（另需待办读写及项目读取）",
}


def catalog_ids(value: object) -> tuple[int, ...]:
    """个人授权编号使用十进制字符串，避免前端浮点截断。"""
    if value == "":
        return ()
    if not isinstance(value, str) or not re.fullmatch(
        r"[1-9][0-9]{0,18}(,[1-9][0-9]{0,18}){0,49}", value
    ):
        raise InvalidSettingError("请选择最多 50 项")
    ids = tuple(map(int, value.split(",")))
    if len(set(ids)) != len(ids) or max(ids) >= 2**63:
        raise InvalidSettingError("编号无效或重复")
    return ids


class McpTool(_Item):
    """首版仅允许宿主实现的个人日历投影，无回调或网络参数。"""

    name: str = Field(pattern=r"^[a-z][a-z0-9_]{0,39}$")
    action: Literal["calendar.list"]
    parameters: list[Literal["limit"]] = Field(min_length=1, max_length=1)
    output: list[Literal["id", "name", "color"]] = Field(min_length=1, max_length=3)
    mode: Literal["read"]
    authorization_version: int = Field(ge=1, le=65535)

    @field_validator("output")
    @classmethod
    def unique_output(cls, fields: list[str]) -> list[str]:
        """拒绝重复列。"""
        if len(set(fields)) != len(fields):
            raise ValueError("重复输出字段")
        return fields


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
    sync: bool = True
    reminder: _Reminder | None = None
    snapshots: list[Snapshot] = []
    device_sync: bool = False
    timer_write: bool = False
    task_sync: bool = False
    task_catalog: bool = False
    project_page: ProjectPage | None = None
    configurable_interval: bool = False
    settings: list[_Setting] = []
    connections: list[_Connection] = []
    routes: list[_Route] = []
    mcp_tools: list[McpTool] = Field(default_factory=list, max_length=16)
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
    # 2.0 候选版仅适用于旧协议。新增入口须重建独立环境。
    legacy = (
        installed == ["2.0.0"]
        and low <= (2, 0, 0) < high
        and not (item.device_sync or item.reminder or item.snapshots or item.timer_write)
    )
    if installed != [SDK_VERSION] and not legacy:
        raise SDKVersionError(f"请在插件独立环境安装 meridian-sdk {SDK_VERSION}")
    if len(set(item.scopes)) != len(item.scopes) or len(set(item.permissions)) != len(
        item.permissions
    ):
        raise ValueError("作用域或权限重复")
    if "user" not in item.scopes and (item.permissions or item.routes or item.connections):
        raise ValueError("个人能力需要用户作用域")
    if item.mcp_tools and (
        installed != [SDK_VERSION]
        or low < (2, 1, 0)
        or item.scopes != ["user"]
        or len({t.name for t in item.mcp_tools}) != len(item.mcp_tools)
        or any(
            t.name.startswith("plugin_") or len(root.name) + len(t.name) > 56
            for t in item.mcp_tools
        )
    ):
        raise ValueError("MCP 工具声明无效")
    if "global" in item.scopes and item.interval is None:
        raise ValueError("全局任务需要执行间隔")
    if len({c.name for c in item.connections}) != len(item.connections):
        raise ValueError("连接标识重复")
    if (item.reminder or item.device_sync or item.snapshots) and "user" not in item.scopes:
        raise ValueError("需要用户作用域")
    if (page := item.project_page) and (
        installed != [SDK_VERSION]
        or low < (2, 1, 0)
        or item.scopes != ["user"]
        or item.sync
        or item.interval
        or item.permissions
        or item.settings
        or item.routes
        or item.timer_write
        or item.device_sync
        or item.snapshots
        or item.connections
        or item.reminder
        or len(set(page.sections)) != len(page.sections)
        or len(set(page.capabilities)) != len(page.capabilities)
        or "projects.summary.read" not in page.capabilities
        or (
            "projects.board.read" in page.capabilities
            and ("projects.detail.read" not in page.capabilities or "tasks" not in page.sections)
        )
        or (
            "projects.task_status.write" in page.capabilities
            and "projects.board.read" not in page.capabilities
        )
        or (
            "projects.timeline.read" in page.capabilities
            and (
                "projects.detail.read" not in page.capabilities
                or not {"events", "tasks"}.intersection(page.sections)
            )
        )
        or (
            "projects.milestones.write" in page.capabilities
            and "projects.timeline.read" not in page.capabilities
        )
        or not page.title.strip()
    ):
        raise ValueError("项目页 v1 需要独立的个人声明和完整的能力依赖")
    if item.task_catalog and not item.task_sync:
        raise ValueError("项目和标签交换需要待办交换声明")
    if item.task_sync and (
        low < (2, 1, 0)
        or "user" not in item.scopes
        or item.device_sync
        or item.project_page
        or item.snapshots
        or item.connections
    ):
        raise ValueError("设备待办同步需要 SDK 2.1 用户入口及单一本地来源")
    if item.timer_write and (
        "user" not in item.scopes
        or item.device_sync
        or item.snapshots
        or any(r.name == "timer_batch" for r in item.routes)
    ):
        raise ValueError("计时写入需要独立的用户入口")
    if item.device_sync and (item.permissions or item.connections or item.snapshots):
        raise ValueError("设备读取协议不能组合写入或连接")
    if item.device_sync:

        def valid_days(setting: _Setting) -> bool:
            low, default, high = setting.minimum, setting.default, setting.maximum
            return (
                low is not None
                and high is not None
                and type(default) is int
                and 1 <= low <= default <= high <= 365
            )

        fields = {s.key: s for s in item.settings if s.scope == "user" and not s.secret}
        if (
            fields["agenda_calendar_ids"].calendar != "list"
            or any(
                type(fields[k].default) is not bool
                for k in ("sync_agenda", "sync_tasks", "sync_important_dates", "sync_live_status")
            )
            or not isinstance(fields["agenda_conflict_mode"].default, str)
            or any(not valid_days(fields[k]) for k in ("agenda_days", "important_dates_days"))
        ):
            raise ValueError("设备同步设置无效")
    if any(
        (item.device_sync and s.key.startswith("sync_item_"))
        or (item.reminder and item.reminder.priorities and s.key.startswith("priority_"))
        for s in item.settings
    ):
        raise ValueError("使用了动态设置的保留名称")
    if item.configurable_interval and (
        not item.sync or not item.interval or "user" not in item.scopes
    ):
        raise ValueError("需要用户同步间隔")
    if item.snapshots:
        if not item.sync or len({v.stream for v in item.snapshots}) != len(item.snapshots):
            raise ValueError("快照流声明无效")
        required = {f"{v.kind}.{action}" for v in item.snapshots for action in ("write", "delete")}
        settings = {s.key: s for s in item.settings if s.scope == "user"}
        if "writable_calendars" not in settings or not isinstance(
            settings["writable_calendars"].default, bool
        ):
            raise ValueError("缺少快照目标模式")
        for spec in item.snapshots:
            key = "calendar_" + spec.stream
            if (
                settings[key].calendar != "writable"
                or settings[key + "_name"].secret
                or not isinstance(settings[key + "_name"].default, str)
            ):
                raise ValueError("快照目标声明无效")
        if set(item.permissions) != required or item.connections:
            raise ValueError("快照须单独声明对应写入和删除权限")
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
    if item.reminder or item.snapshots or item.device_sync:
        data += repr((item.reminder, item.snapshots, item.device_sync))
    if item.timer_write:
        data += ".timer.write"
    if item.task_sync:
        data += ".tasks.sync.v1"
    if item.task_catalog:
        data += ".catalog.v1"
    if item.project_page:
        data += item.project_page.model_dump_json()
    if item.mcp_tools:
        data += repr([tool.model_dump_json() for tool in item.mcp_tools])
    return "sdk_grant_" + hashlib.sha256(data.encode()).hexdigest()[:20]


def _audience(value: SettingValue) -> None:
    if not isinstance(value, str) or not re.fullmatch(
        r"\*|[1-9][0-9]{0,17}(?:,[1-9][0-9]{0,17})*", value
    ):
        raise InvalidSettingError("使用 * 或逗号分隔的用户编号")


def _validate_url(value: SettingValue) -> None:
    if value == "":
        return
    try:
        if not isinstance(value, str) or any(ord(char) < 32 for char in value):
            raise ValueError
        url = urlsplit(value.strip())
        if (
            url.scheme not in ("http", "https")
            or not url.hostname
            or "%" in url.hostname
            or url.port == 0
            or url.username is not None
            or url.query
            or url.fragment
            or not url.hostname.encode("idna").rstrip(b".")
        ):
            raise ValueError
    except ValueError as exc:
        raise InvalidSettingError("请填写不含凭据、查询或片段的 HTTP(S) 根地址") from exc


def register_settings(ctx: PluginContext, item: Declaration) -> None:
    """将宿主策略、连接槽和插件字段登记到现有设置表单。"""
    ctx.v2_scopes = frozenset(item.scopes)
    ctx.set_user_enabled_default(False)
    seen: set[str] = {"enabled"}

    def add(
        key: str,
        label: str,
        default: str | bool | int | list[int],
        *,
        field: _Setting | None = None,
        admin: bool = False,
        secret: bool = False,
    ) -> None:
        if key in seen or (is_secret_setting_key(key) and not secret):
            raise ValueError("重复设置键或未声明敏感项")
        seen.add(key)
        if secret and default != "":
            raise ValueError("秘密默认值必须为空")
        spec = field or _Options()
        if spec.calendar == "writable" and default == 0:
            kind = SettingType.COLLECTION
        elif spec.calendar == "list" and default == []:
            kind = SettingType.COLLECTION_LIST
        elif spec.calendar or isinstance(default, list):
            raise ValueError("日历默认值无效")
        else:
            kind = {str: SettingType.STR, int: SettingType.INT, bool: SettingType.BOOL}[
                type(default)
            ]
        if spec.bound_to and (
            not secret
            or admin
            or not set(spec.bound_to)
            <= {
                s.key
                for s in item.settings
                if s.scope == "user" and not s.secret and s.default == ""
            }
        ):
            raise ValueError("凭据绑定字段无效")
        register = ctx.register_admin_setting if admin else ctx.register_user_setting
        register(
            SettingDescriptor(
                key=key,
                description=label,
                type=kind,
                default=default,
                secret=secret,
                minimum=spec.minimum,
                maximum=spec.maximum,
                choices=tuple(spec.choices) if spec.choices else None,
                notes=spec.notes,
                visible_when_key=spec.visible_when_key,
                visible_when_equals=spec.visible_when_equals,
                collection_kind="calendar" if spec.calendar else None,
                collection_writable_only=spec.calendar == "writable",
                validator=_validate_url if spec.http_url else None,
            )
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
                        *(
                            f"MCP {tool.name} 读取日历（{', '.join(tool.output)}）"
                            for tool in item.mcp_tools
                        ),
                        *(["设备待办同步（需另行授权）"] if item.task_sync else []),
                        *(
                            ["项目和标签交换（须单独勾选范围并签发权限）"]
                            if item.task_catalog
                            else []
                        ),
                        *([] if not item.project_page else item.project_page.capabilities),
                        *(["设备计时写入（须另行开启并签发专用权限）"] if item.timer_write else []),
                        *([item.reminder.description] if item.reminder else []),
                        *(
                            [
                                "向设备提供已选日程、本人待办、重要日期、运行工时及已选同步项，按下方开关生效，并发送变更信号"
                            ]
                            if item.device_sync
                            else []
                        ),
                        *(
                            ["按下方各路选择写入及删除本人日历中的插件资源，或创建只读日历"]
                            if item.snapshots
                            else []
                        ),
                        *(r.description for r in item.routes),
                        *(c.description for c in item.connections),
                    ]
                )
                or "个人配置"
            ),
            False,
        )
        if page := item.project_page:
            add("sdk_page_projects", "允许查看的项目（最多 50 个）", "")
            add(
                "sdk_page_calendars",
                "允许查看的本地日历",
                [],
                field=_Setting(
                    key="calendars", description="允许查看的本地日历", calendar="list", default=[]
                ),
            )
            add("sdk_page_summary", "允许显示项目汇总", False)
            if "projects.detail.read" in page.capabilities:
                add("sdk_page_detail", "允许显示明细并跳转原生记录", False)
            if "projects.timeline.read" in page.capabilities:
                add(
                    "sdk_timeline_read", "允许查看所选项目的里程碑和已授权待办、日程的时间线", False
                )
            if "projects.milestones.write" in page.capabilities:
                add(
                    "sdk_milestones_write",
                    "允许本人新增和修改所选项目的里程碑（不改待办和日程）",
                    False,
                )
            if "projects.task_status.write" in page.capabilities:
                add(
                    "sdk_board_write",
                    "允许本人从看板修改单条待办状态（仅所选写入日历与页面可见范围的交集）",
                    False,
                )
                add(
                    "sdk_board_calendars",
                    "看板允许改状态的本地日历（也须在页面读取范围内）",
                    [],
                    field=_Setting(
                        key="calendars", description="看板写入日历", calendar="list", default=[]
                    ),
                )
            labels = {"tasks": "待办", "events": "日程", "time": "工时"}
            for section in page.sections:
                add("sdk_page_" + section, "允许读取" + labels[section], False)
            if "time" in page.sections:
                add("sdk_page_independent", "允许计入并查看无关联日历资源的独立工时", False)
        if item.task_catalog:
            add("sdk_catalog_projects", "授权项目（最多 50 项，新建后仍需勾选）", "")
            add("sdk_catalog_tags", "授权标签（最多 50 项，新建后仍需勾选）", "")
            for scope, description in CATALOG_PERMISSIONS.items():
                add("sdk_" + scope.replace(".", "_"), description, False)
        if item.task_sync:
            add(
                "sdk_tasks_read",
                "允许读取所选日历内普通待办的标题、描述和完成状态，默认仅无项目。开启项目读取可扩展至勾选项目"
                if item.task_catalog
                else "允许设备读取所选日历内无项目、无父项的非重复待办标题、描述和完成状态",
                False,
            )
            add(
                "sdk_tasks_write",
                "允许已授权读取的设备新增待办、修改标题和描述、完成或重开（不删除）",
                False,
            )
        if item.timer_write:
            add(
                "sdk_timer_write",
                "允许已授权设备为本插件映射的本人待办补传一条关联计时，查看该设备的待处理冲突",
                False,
            )
            add(
                "sdk_timer_state",
                "允许另行授权的原设备读取本人的指定联动变化，并由本人在网页交接持有方",
                False,
            )
        if (item.permissions or item.timer_write or item.task_sync) and not item.snapshots:
            ctx.register_user_setting(
                SettingDescriptor(
                    key="sdk_calendar",
                    type=SettingType.COLLECTION,
                    collection_kind="calendar",
                    collection_writable_only=item.timer_write
                    or item.task_sync
                    or any(p.endswith((".write", ".delete")) for p in item.permissions),
                    description="授权日历（"
                    + ", ".join(
                        [
                            *item.permissions,
                            *(["待办同步"] if item.task_sync else []),
                            *(["timer.write"] if item.timer_write else []),
                        ]
                    )
                    + "）",
                    default=0,
                )
            )

    if item.configurable_interval:
        ctx.register_admin_setting(
            SettingDescriptor(
                key="interval_seconds",
                type=SettingType.INT,
                default=item.interval or 3600,
                minimum=300,
                maximum=86400,
                description="同步间隔秒数（最短 5 分钟）",
                on_change=OnChange.RESCHEDULE_JOBS,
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
            field=setting,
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
