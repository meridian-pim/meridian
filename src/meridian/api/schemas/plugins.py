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
