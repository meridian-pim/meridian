"""插件列表与设置 REST 模型。"""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, Field, StrictBool, StrictInt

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
    project_page: str | None = None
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


type PageSection = Literal["tasks", "events", "time"]


class ProjectPageIn(BaseModel, extra="forbid"):
    """只接收时间窗和受控的单项目分页上下文。"""

    start: datetime
    end: datetime
    project_id: StrictInt | None = Field(None, gt=0, lt=2**53)
    section: PageSection | None = None
    after: str = Field("0", pattern=r"^(0|[1-9][0-9]{0,17})$")
    limit: StrictInt = Field(25, ge=1, le=50)


class ProjectMetric(BaseModel):
    """未授权的指标为空，区别于已授权的零值。"""

    id: int
    name: str
    completed: int | None = None
    total: int | None = None
    recurring: int | None = None
    events: int | None = None
    seconds: int | None = None


class ProjectEntry(BaseModel):
    """原生跳转只接受当前栏目中的资源编号。"""

    id: str
    title: str
    at: datetime | None
    completed: bool | None = None
    recurring: bool = False
    seconds: int | None = None
    all_day: bool = False


class ProjectPageOut(BaseModel):
    """声明式页面 v1 同时限制输出字段和行数。"""

    title: str
    progress: Literal["leaves", "all"]
    sections: list[PageSection]
    projects: list[ProjectMetric]
    section: PageSection | None = None
    entries: list[ProjectEntry] = Field(default_factory=list)
    next_after: str | None = None
    board: bool = False
    timeline: bool = False


type BoardTarget = Literal["NEEDS-ACTION", "IN-PROCESS", "COMPLETED"]
type BoardStatus = Literal["NEEDS-ACTION", "IN-PROCESS", "COMPLETED", "CANCELLED", "OTHER"]


class ProjectBoardIn(BaseModel, extra="forbid"):
    """各状态列独立翻页，页码从零开始。"""

    project_id: StrictInt = Field(gt=0, lt=2**53)
    pages: dict[BoardStatus, StrictInt] = Field(default_factory=dict)


class BoardCard(BaseModel):
    """卡片仅含已获准的任务上下文和可选状态。"""

    id: str
    title: str
    calendar: str
    parent_id: str | None
    parent_title: str | None
    due: datetime | None
    all_day: bool
    recurring: bool
    revision: str
    targets: list[BoardTarget]


class BoardColumn(BaseModel):
    """总数覆盖已授权的整列，卡片仅覆盖当前页。"""

    status: BoardStatus
    total: int = 0
    page: int = 0
    cards: list[BoardCard] = Field(default_factory=list)


class ProjectBoardOut(BaseModel):
    """项目看板的一次读取快照。"""

    columns: list[BoardColumn]
    size: int
    writable: bool


class BoardMove(BaseModel, extra="forbid"):
    """一次只修改一个已核对版本的本地待办。"""

    project_id: StrictInt = Field(gt=0, lt=2**53)
    id: str = Field(pattern=r"^[1-9][0-9]{0,18}$")
    revision: str = Field(pattern=r"^[0-9a-f]{64}$")
    target: BoardTarget


def _civil_day(value: object) -> date:
    if isinstance(value, str) and len(value) == 10 and value[4] == value[7] == "-":
        return date.fromisoformat(value)
    raise ValueError("请使用 YYYY-MM-DD 日期")


_CivilDay = Annotated[date, BeforeValidator(_civil_day)]


class TimelineIn(BaseModel, extra="forbid"):
    """按用户民用日读取一个项目的一页数据。"""

    project_id: StrictInt = Field(gt=0, lt=2**53)
    first: _CivilDay
    last: _CivilDay
    view: Literal["scheduled", "milestones", "unscheduled", "series"]
    page: StrictInt = Field(ge=0, le=2**31 - 1)


class TimelineRow(BaseModel):
    """以日期作为图的粒度，精确时刻仅用于非全天的原生记录。"""

    kind: Literal["tasks", "events", "milestones"]
    id: str
    title: str
    calendar: str | None
    start: date | None
    end: date | None
    start_at: datetime | None
    end_at: datetime | None
    all_day: bool
    done: bool
    revision: StrictInt | None


class TimelineOut(BaseModel):
    """排期快照，里程碑写入能力独立于看板权限。"""

    writable: bool
    total: int
    size: int
    page: int
    rows: list[TimelineRow]


class MilestoneIn(BaseModel, extra="forbid"):
    """客户端为新节点分配随机标识，更新必须携带当前版本。"""

    project_id: StrictInt = Field(gt=0, lt=2**53)
    id: str = Field(pattern=r"^[a-f0-9]{32}$")
    revision: StrictInt = Field(ge=0, lt=2**53)
    title: str = Field(min_length=1, max_length=160, pattern=r"^[^\x00-\x1f\x7f]+$")
    target: _CivilDay
    done: StrictBool


class DeviceIdentityOut(BaseModel):
    """仅当前账号和插件的有效授权。设备标识与联动协议的 peer_id 一致。"""

    user_id: str
    device_id: str
    plugin_id: str
    scopes: list[str]
    expires_at: datetime | None
    key_version: int
    task_scope: str | None = None
    catalog_scope: str | None = None
    issuance: Literal["issued", "rotated", "unknown"]


class TaskValues(BaseModel, extra="forbid"):
    """设备可交换的完整字段。空描述使用空字符串。"""

    title: str = Field(max_length=512, pattern=r"^[^\x00-\x1f\x7f]+$")
    description: str = Field(max_length=4096, pattern=r"^[^\x00-\x08\x0b-\x1f\x7f]*$")
    done: StrictBool


class TaskBase(BaseModel, extra="forbid"):
    """原样回传的基线，设备不能自行生成。"""

    id: str = Field(pattern=r"^[1-9][0-9]{0,18}$")
    values: TaskValues
    state: str = Field(pattern=r"^[0-9a-f]{64}$")
    version: str = Field(pattern=r"^[0-9a-f]{64}$")


class TaskExchange(BaseModel, extra="forbid"):
    """首次预览和提交共用的单项意图。"""

    catalog_scope: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    scope: str = Field(pattern=r"^[0-9a-f]{64}$")
    remote: str = Field(min_length=1, max_length=180, pattern=r"^[^\x00-\x1f\x7f]+$")
    action: Literal["create", "bind", "edit", "delete"]
    values: TaskValues | None = None
    base: TaskBase | None = None


class TaskSubmission(TaskExchange):
    """一次提交和幂等回执的标识。"""

    op_id: str = Field(pattern=r"^[a-zA-Z0-9_.:-]{1,96}$")
    confirmation: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class TaskScan(BaseModel, extra="forbid"):
    """首轮省略游标仅预览；随后回传宿主游标确认上一页。"""

    catalog_scope: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    scope: str = Field(pattern=r"^[0-9a-f]{64}$")
    cursor: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    limit: StrictInt = Field(default=20, ge=1, le=25)


class TaskDecision(BaseModel, extra="forbid"):
    """仅本人网页提交的单个冲突选择。"""

    conflict_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    expected: str = Field(pattern=r"^[a-f0-9]{64}$")
    choice: Literal["keep", "apply"]


class CatalogRead(BaseModel, extra="forbid"):
    """仅读取该设备获准的一类对象。"""

    scope: str = Field(pattern=r"^[0-9a-f]{64}$")
    kind: Literal["projects", "tags"]


class CatalogLookup(CatalogRead):
    """按宿主稳定编号复核一个对象，不接收游标或名称。"""

    id: str = Field(pattern=r"^[1-9][0-9]{0,18}$")


class CatalogScan(CatalogRead):
    """按设备游标分页获取目录变化。"""

    cursor: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    limit: StrictInt = Field(default=20, ge=1, le=25)


class CatalogBase(BaseModel, extra="forbid"):
    """设备原样回传的项目或标签基线。"""

    id: str = Field(pattern=r"^[1-9][0-9]{0,18}$")
    name: str = Field(max_length=255)
    version: str = Field(pattern=r"^[0-9a-f]{64}$")


class CatalogItemOut(BaseModel):
    """与变化流单行相同的当前设备投影。"""

    base: CatalogBase
    remote: str | None
    origin_op_id: str | None


class CatalogTask(BaseModel, extra="forbid"):
    """已确认关联的任务，版本来自扩展待办投影。"""

    id: str = Field(pattern=r"^[1-9][0-9]{0,18}$")
    remote: str = Field(min_length=1, max_length=180, pattern=r"^[^\x00-\x1f\x7f]+$")
    version: str = Field(pattern=r"^[0-9a-f]{64}$")


class CatalogIntent(BaseModel, extra="forbid"):
    """单项意图。解绑项目必须显式指定动作。"""

    scope: str = Field(pattern=r"^[0-9a-f]{64}$")
    kind: Literal["projects", "tags"]
    action: Literal["create", "bind", "rename", "assign", "unassign"]
    remote: str | None = Field(
        default=None, min_length=1, max_length=180, pattern=r"^[^\x00-\x1f\x7f]+$"
    )
    name: str | None = Field(
        default=None, min_length=1, max_length=120, pattern=r"^[^\x00-\x1f\x7f]+$"
    )
    base: CatalogBase | None = None
    task: CatalogTask | None = None


class CatalogSubmission(CatalogIntent):
    """精确确认本设备的单项预览。"""

    op_id: str = Field(pattern=r"^[a-zA-Z0-9_.:-]{1,96}$")
    confirmation: str = Field(pattern=r"^[a-f0-9]{64}$")
