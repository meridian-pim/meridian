"""待办 REST pydantic 模型。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from meridian.api.schemas.common import JsonTemporal, RecurrenceScopeIn, TimeTypeIn
from meridian.api.schemas.events import AlarmComplexityOut, AlarmIn, EventOccurrenceOut

type PriorityBandIn = Literal["high", "medium", "low", "none"]


class ProjectCreateIn(BaseModel, extra="forbid"):
    """创建当前用户的个人项目。"""

    name: str = Field(min_length=1, max_length=120)

    folder_id: int | None = Field(default=None, gt=0, le=2**53 - 1)
    revision: str | None = None


class FolderCreateIn(BaseModel, extra="forbid"):
    """在已查看的目录中创建子目录。"""

    name: str = Field(min_length=1, max_length=120)
    parent_id: int | None = Field(default=None, gt=0, le=2**53 - 1)
    revision: str


class CatalogEditIn(FolderCreateIn):
    """移动或重命名，必须明确给出目标目录，null 代表根目录。"""

    parent_id: int | None = Field(gt=0, le=2**53 - 1)


class CatalogEntry(BaseModel):
    """目录项的父级始终是文件夹。"""

    id: int
    parent_id: int | None
    name: str


class ProjectCatalog(BaseModel):
    """用户目录的扁平快照，无递归层级限制。"""

    revision: str
    folders: list[CatalogEntry]
    projects: list[CatalogEntry]


class ProjectOut(BaseModel):
    """可跨日历使用的项目。"""

    id: int
    name: str


class TaskLinkIn(BaseModel, extra="forbid"):
    """缺省字段保留，显式 null 解除归属。"""

    parent_revision: str | None = Field(
        default=None, max_length=256, description="指定父项时传其 resource_revision"
    )
    parent_id: int | None = Field(default=None, gt=0, le=2**53 - 1)
    project_id: int | None = Field(default=None, gt=0, le=2**53 - 1)


class TaskLinkUpdateIn(TaskLinkIn):
    """归属编辑以打开时的资源版本为准。"""

    resource_revision: str = Field(min_length=1, max_length=256)
    expected_project_id: int | None = None


class TaskLinkOut(BaseModel):
    """资源级归属，同一待办的所有实例共享。"""

    resource_id: int
    parent_id: int | None
    project_id: int | None


class TaskOrganizationOut(BaseModel):
    """当前账号的项目与有效待办归属。"""

    projects: list[ProjectOut]
    links: list[TaskLinkOut]


class TaskCreateIn(BaseModel):
    organization: TaskLinkIn | None = None
    calendar_id: int
    summary: str = Field(min_length=1)
    time_type: TimeTypeIn | None = None
    dtstart: JsonTemporal | None = None
    due: JsonTemporal | None = None
    tzid: str | None = None
    description: str | None = None
    location: str | None = None
    status: str | None = None
    classification: str | None = None
    rrule: str | None = None
    categories: list[str] = Field(default_factory=list)
    percent_complete: int | None = Field(default=None, ge=0, le=100)
    completed: JsonTemporal | None = None
    priority: int | None = Field(default=None, ge=0, le=9)
    reminder_minutes: int | None = Field(default=None, ge=0)
    alarms: list[AlarmIn] | None = None


class TaskPatchIn(BaseModel):
    project_id: int | None = Field(default=None, gt=0, le=2**53 - 1)
    project_revision: str | None = Field(default=None, max_length=512)
    summary: str | None = None
    description: str | None = None
    location: str | None = None
    status: str | None = None
    classification: str | None = None
    time_type: TimeTypeIn | None = None
    dtstart: JsonTemporal | None = None
    due: JsonTemporal | None = None
    tzid: str | None = None
    rrule: str | None = None
    categories: list[str] | None = None
    percent_complete: int | None = Field(default=None, ge=0, le=100)
    completed: JsonTemporal | None = None
    priority: int | None = Field(default=None, ge=0, le=9)
    reminder_minutes: int | None = Field(default=None, ge=0)
    alarms: list[AlarmIn] | None = None
    calendar_id: int | None = None
    scope: RecurrenceScopeIn = "all"
    recurrence_id: str | None = None


class TaskOccurrenceOut(EventOccurrenceOut):
    """窗口内待办实例；无日期项起止时间为空，全天项的起止与 due 使用民用日期。"""

    resource_revision: str | None = None
    instance_start: str | None  # type: ignore[assignment]
    instance_end: str | None  # type: ignore[assignment]
    undated: bool


class TaskOut(BaseModel):
    """待办主组件详情。"""

    project_id: int | None = None
    project_revision: str | None = None
    id: int | str
    href: str
    etag: str
    uid: str
    collection_id: int
    component_type: Literal["VTODO"]
    summary: str | None
    description: str | None
    location: str | None
    status: str | None
    classification: str | None
    categories: list[str]
    rrule: str | None
    time_type: TimeTypeIn
    tzid: str | None
    dtstart: str | None
    dtend: str | None
    tags: list[str]
    is_recurring: bool
    undated: bool
    due: str | None
    percent_complete: int | None
    completed: str | None
    priority: int | None
    reminder_minutes: int | None
    alarms: list[AlarmIn] = Field(default_factory=list)
    unsupported_alarm_count: int = 0
    alarm_complexity: AlarmComplexityOut
    raw_data: str
