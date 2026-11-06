"""历史、导入导出、回收站、标签、搜索、Highlights 的 REST pydantic 模型。"""

from __future__ import annotations

from typing import Literal, TypedDict

from pydantic import BaseModel, ConfigDict, Field

type ResourceKind = Literal["event", "task", "contact", "time_record"]
# 回收站不按类型过滤时会列出该用户全部软删资源，其中可能有 DAV 客户端存进来的
# VJOURNAL / VFREEBUSY。这些 Meridian 没有对应视图，但必须能列出来让用户恢复或清空，
# 所以比 ResourceKind 多两档；否则一条 VJOURNAL 会让整个回收站响应校验失败。
type TrashEntryKind = Literal["event", "task", "contact", "journal", "other"]
type HistoryChangeType = Literal["create", "update", "delete", "restore"]
type HistoryActorType = Literal["user", "system", "agent", "external"]
type HistorySource = Literal["dav", "compat", "rest", "mcp", "sync", "job", "import"]
type IcalComponentType = Literal["VEVENT", "VTODO", "VJOURNAL"]
type SourceTypeOut = Literal["local", "external", "generated"]


class HistoryVersionOut(BaseModel):
    """资源的一条历史版本摘要（不含解析快照与 diff）。"""

    version: int
    change_type: HistoryChangeType
    source: HistorySource
    actor_type: HistoryActorType
    actor_id: int | None = None
    client_info: str | None = None
    etag: str | None = None
    restored_from: int | None = None
    created_at: str | None = None
    raw_data: str | None = None


class HistoryIcalParsedOut(BaseModel):
    """iCalendar 版本快照的解析摘要。"""

    uid: str
    component_type: IcalComponentType
    summary: str | None = None
    description: str | None = None
    location: str | None = None
    status: str | None = None
    categories: list[str]
    rrule: str | None = None


class HistoryVcardParsedOut(BaseModel):
    """vCard 版本快照的解析摘要。"""

    uid: str
    fn: str | None = None
    organization: str | None = None
    categories: list[str]


class HistoryDiffHunkOut(BaseModel):
    """相邻版本之间单个字段的变更。"""

    path: str
    old: str | None = None
    new: str | None = None


class HistoryVersionDetailOut(HistoryVersionOut):
    """单个历史版本：摘要 + 解析快照 + 与上一版的结构化 diff。"""

    parsed: HistoryIcalParsedOut | HistoryVcardParsedOut | None = None
    diff: list[HistoryDiffHunkOut]


class ResourceAckOut(BaseModel):
    """恢复/回滚后的资源定位信息（不含 collection_id）。"""

    id: int
    href: str
    etag: str
    uid: str | None = None


class ImportResultOut(BaseModel):
    """导入 .ics / .vcf 的计数与逐条错误。"""

    collection_id: int
    created: int
    skipped: int
    overwritten: int
    duplicated: int
    failed: int
    errors: list[str]
    truncated: bool = False


class TrashEntryOut(BaseModel):
    """回收站中的一条已软删资源。"""

    id: int
    type: TrashEntryKind
    title: str | None = None
    uid: str | None = None
    href: str
    collection_id: int
    deleted_at: str | None = None
    etag: str


class TagCountsOut(BaseModel):
    """标签在事件 / 待办 / 联系人上的使用计数。"""

    event: int
    task: int
    contact: int


class TagOut(BaseModel):
    """标签及其跨类型使用计数。"""

    name: str
    display_name: str
    color: str | None = None
    counts: TagCountsOut


class TagPatchIn(BaseModel):
    """改色或重命名标签；省略的字段保持不变。"""

    model_config = ConfigDict(extra="forbid")
    color: str | None = None
    name: str | None = Field(default=None, min_length=1, max_length=255)


class TagOrderIn(BaseModel):
    """用户提交的标签显示顺序。"""

    model_config = ConfigDict(extra="forbid")
    names: list[str] = Field(max_length=10000)


class TagOperationOut(BaseModel):
    """标签重命名 / 合并 / 删除任务的入队回执与进度。"""

    id: int
    state: str
    processed: int
    total: int
    error: str | None = None


class SearchHitExtraOut(TypedDict, total=False):
    """搜索命中的附加字段；仅出现有值的键。"""

    status: str
    priority: int
    source_type: SourceTypeOut


class SearchHitOut(BaseModel):
    """跨类型搜索的一条命中。"""

    kind: ResourceKind
    id: int | str
    collection_id: int
    uid: str | None = None
    summary: str | None = None
    snippet: str | None = None
    score: float
    instance_start: str | None = None
    extra: SearchHitExtraOut = Field(default_factory=SearchHitExtraOut)
    overlay: Literal["none", "patch", "hide", "add"] = "none"
    overlay_hidden: bool = False


class PluginSearchHitOut(BaseModel):
    """插件搜索命中。与一等 events/tasks/contacts/time_records 分开。"""

    plugin_id: str
    kind: str
    id: str
    title: str
    href: str | None = None
    snippet: str | None = None
    score: float = 0.0


class SearchOut(BaseModel):
    """跨类型搜索结果：按 kind 分组，并带扁平 items、插件命中与游标。"""

    events: list[SearchHitOut]
    tasks: list[SearchHitOut]
    contacts: list[SearchHitOut]
    time_records: list[SearchHitOut]
    items: list[SearchHitOut]
    plugin_hits: list[PluginSearchHitOut] = Field(default_factory=list)
    next_cursor: str | None = None


class SearchKindsOut(BaseModel):
    """服务端宣告的可搜 kinds：一等四类 + 已启用插件 kind。"""

    kinds: list[str]
    plugin_kinds: list[str]


class HighlightOccurrenceOut(BaseModel):
    """Highlights 窗口内的一条派生事件实例。"""

    resource_id: int
    collection_id: int
    recurrence_id: str | None = None
    instance_start: str
    instance_end: str
    tags: list[str]


class HighlightEventTemplate(BaseModel):
    """一种重要日期的日历标题与详情模板。"""

    summary_template: str = Field(min_length=1, max_length=4_096)
    description_template: str = Field(max_length=4_096)


class HighlightEventTemplates(BaseModel):
    """生日、纪念日和自定义重要日期的模板。"""

    birthday: HighlightEventTemplate
    anniversary: HighlightEventTemplate
    custom: HighlightEventTemplate


class HighlightSettingsValues(BaseModel):
    """当前用户的 Highlights 年份范围与事件模板。"""

    past_window_years: int = Field(ge=0, le=50)
    future_window_years: int = Field(ge=0, le=50)
    templates: HighlightEventTemplates


class HighlightSettingsIn(HighlightSettingsValues):
    """保存用户 Highlights 设置的请求体。"""


class HighlightTemplateVariableOut(BaseModel):
    """Highlights 模板变量及其含义。"""

    name: str
    description: str


class HighlightSettingsOut(BaseModel):
    """当前用户 Highlights 设置、可恢复默认值和模板变量。"""

    values: HighlightSettingsValues
    defaults: HighlightSettingsValues
    variables: list[HighlightTemplateVariableOut]
