"""管理 REST pydantic 模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from meridian.domain.users.service import MIN_PASSWORD_LENGTH

type SettingScalar = bool | int | str


class AdminSettingOut(BaseModel):
    key: str
    group: str
    value: SettingScalar | None
    default: SettingScalar | None
    type: str
    allowed_values: list[str] | None = None
    minimum: int | None = None
    maximum: int | None = None
    description: str
    notes: str = ""
    restart_required: bool
    on_change: str
    overridden: bool
    takes_effect_immediately: bool
    secret: bool = False


class AdminSettingsOut(BaseModel):
    items: list[AdminSettingOut]
    pending_restart: list[str]


class AdminSettingWriteIn(BaseModel):
    key: str = Field(min_length=1)
    value: SettingScalar | None = None
    unset: bool = False


class AdminSettingsPatchIn(BaseModel):
    items: list[AdminSettingWriteIn] = Field(min_length=1)
    apply: bool = False


class AdminDatabaseOut(BaseModel):
    server_version: str
    pool_size: int
    checked_out: int
    size_bytes: int


class AdminMigrationsOut(BaseModel):
    current: str | None
    head: str | None
    behind: bool


class AdminCountsOut(BaseModel):
    users: int
    active_users: int
    administrators: int
    resources: int
    tombstones: int
    resource_versions: int
    collections: int
    vevent: int
    vtodo: int
    vcard: int
    vjournal: int


class AdminBuildOut(BaseModel):
    git_commit: str | None
    build_time: str | None
    commit_offset: int = 0


class AdminServerConfigOut(BaseModel):
    database_configured: bool
    app_secret_configured: bool
    auto_migrate: bool
    scheduler_enabled: bool
    db_preflight: bool
    log_level: str
    log_format: str
    dev_watermark: bool
    plugins_directory_configured: bool


class AdminSystemOut(BaseModel):
    name: str
    version: str
    base_url: str
    pending_restart: list[str]
    restart_strategy: str
    started_at: datetime
    server_config: AdminServerConfigOut
    database: AdminDatabaseOut
    migrations: AdminMigrationsOut
    counts: AdminCountsOut
    build: AdminBuildOut


class AdminJobRunOut(BaseModel):
    id: int
    job_name: str
    queue_id: int | None
    trigger: str
    status: str
    attempt: int
    started_at: datetime
    finished_at: datetime | None
    duration_ms: int | None
    heartbeat_at: datetime
    progress: dict[str, Any]
    checkpoint: dict[str, Any] | None
    stats: dict[str, Any]
    error: str | None
    actor_id: int | None
    worker_id: str | None


class AdminJobDescriptorOut(BaseModel):
    name: str
    title: str
    description: str
    hidden: bool
    resumable: bool
    default_cron: str | None
    default_interval_seconds: int | None
    timeout_seconds: int | None
    max_attempts: int
    parallel: bool
    max_concurrent_runs: int
    after: str | None
    after_condition: str
    enabled: bool | None = None
    last_run: AdminJobRunOut | None = None
    next_run_at: datetime | None = None


class AdminJobQueueItemOut(BaseModel):
    id: int
    job_name: str
    state: str
    payload: dict[str, Any]
    dedupe_key: str | None
    after_queue_id: int | None
    priority: int
    run_after: datetime
    attempts: int
    max_attempts: int
    locked_by: str | None
    locked_at: datetime | None
    cancel_requested_at: datetime | None
    waiting_reason: str | None
    last_error: str | None
    enqueued_by: str | None
    created_at: datetime
    updated_at: datetime


class AdminJobQueueCountsOut(BaseModel):
    pending: int = 0
    waiting: int = 0
    running: int = 0
    done: int = 0
    failed: int = 0
    cancelled: int = 0


class AdminJobRunPageOut(BaseModel):
    items: list[AdminJobRunOut]
    next_cursor: str | None = None


class AdminJobsOut(BaseModel):
    descriptors: list[AdminJobDescriptorOut]
    queue_counts: AdminJobQueueCountsOut
    items: list[AdminJobQueueItemOut]
    next_cursor: str | None = None
    runs: AdminJobRunPageOut


class AdminJobEnqueueIn(BaseModel):
    name: str = Field(min_length=1)
    payload: dict[str, Any] | None = None
    dedupe_key: str | None = None


class AdminRestartIn(BaseModel):
    confirm: Literal["restart"]


class AdminRestartOut(BaseModel):
    queue_id: int
    job_name: str
    state: str
    restart_strategy: str


type AdminHistoryChangeType = Literal["create", "update", "delete", "restore"]
type AdminHistorySource = Literal["dav", "compat", "rest", "mcp", "sync", "job", "import"]
type AdminActorType = Literal["user", "system", "agent", "external"]
type AdminComponentType = Literal["VEVENT", "VTODO", "VJOURNAL", "VCARD"]
type AdminResourceKind = Literal["event", "task", "contact"]
type AdminCollectionKind = Literal["calendar", "addressbook"]
type AdminCollectionSource = Literal["local", "external", "generated"]


class AdminUserOut(BaseModel):
    id: int
    username: str
    display_name: str
    email: str | None
    is_admin: bool
    is_active: bool
    default_tzid: str
    week_start: int
    created_at: datetime
    dav_credential_count: int
    mcp_token_count: int


class AdminUserCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=1024)
    display_name: str | None = Field(default=None, max_length=255)
    email: str | None = None
    default_tzid: str | None = Field(default=None, max_length=64)
    week_start: int | None = Field(default=None, ge=1, le=7)
    is_admin: bool = False


class AdminUserPatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: str | None = Field(default=None, min_length=1, max_length=255)
    email: str | None = None
    default_tzid: str | None = Field(default=None, max_length=64)
    week_start: int | None = Field(default=None, ge=1, le=7)
    is_admin: bool | None = None
    is_active: bool | None = None


class AdminPasswordResetIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=1024)


class AdminDavCredentialOut(BaseModel):
    """DAV 应用密码的元数据。明文只在签发时返回一次，这里永远没有。

    ``display_id`` 是给同名 label 去重用的短标识，**不是密码前缀**——DAV 密码是
    不透明随机串。别照着 MCP 令牌的 ``prefix`` 理解。
    """

    id: int
    user_id: int
    username: str
    label: str
    display_id: str
    created_at: datetime
    last_used_at: datetime | None
    last_user_agent: str | None
    revoked_at: datetime | None
    show_original: bool


class AdminDavCredentialCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: int
    label: str = Field(min_length=1, max_length=255)
    show_original: bool = False


class AdminDavCredentialPatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    show_original: bool


class AdminDavCredentialCreatedOut(AdminDavCredentialOut):
    """签发响应。``password`` 只在这一次出现，之后任何接口都取不到。"""

    password: str


class AdminMcpTokenOut(BaseModel):
    """MCP 令牌元数据。``prefix`` 是令牌 ``mrd_<id>_<secret>`` 真实的公开前缀，
    用户可以拿它和手里的令牌对上；秘密段只在签发时返回一次。
    """

    id: int
    user_id: int
    username: str
    label: str
    prefix: str
    created_at: datetime
    last_used_at: datetime | None
    revoked_at: datetime | None
    show_original: bool


class AdminMcpTokenCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: int
    label: str = Field(min_length=1, max_length=255)
    show_original: bool = False


class AdminMcpTokenPatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    show_original: bool


class AdminMcpTokenCreatedOut(AdminMcpTokenOut):
    token: str


class AdminWidgetTokenOut(BaseModel):
    """Widget 令牌元数据。``prefix`` 是 ``wdg_<id>_<secret>`` 的公开前缀。"""

    id: int
    user_id: int
    username: str
    label: str
    prefix: str
    allowed_cidrs: str
    created_at: datetime
    last_used_at: datetime | None
    revoked_at: datetime | None


class AdminWidgetTokenCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: int
    label: str = Field(min_length=1, max_length=255)
    allowed_cidrs: str = ""


class AdminWidgetTokenCreatedOut(AdminWidgetTokenOut):
    token: str


class AdminPluginApiPermissionOut(BaseModel):
    """当前启用插件登记的一项 API 权限。"""

    plugin_id: str
    key: str
    scope: str
    title: str
    description: str


class AdminPluginApiTokenOut(BaseModel):
    """程序化插件客户端 Token 元数据；不包含密钥或摘要。"""

    id: int
    user_id: int
    username: str
    label: str
    prefix: str
    scopes: list[str]
    created_at: datetime
    expires_at: datetime | None
    last_used_at: datetime | None
    revoked_at: datetime | None


class AdminPluginApiTokenCreateIn(BaseModel):
    """管理员签发插件 API Token 的请求参数。"""

    model_config = ConfigDict(extra="forbid")
    user_id: int
    label: str = Field(min_length=1, max_length=255)
    scopes: list[str] = Field(min_length=1)
    expires_at: datetime | None = None


class AdminPluginApiTokenCreatedOut(AdminPluginApiTokenOut):
    """签发响应；Token 明文只在此响应出现一次。"""

    token: str


class AdminPluginApiPermissionsOut(BaseModel):
    """当前可授予插件 API Token 的权限清单。"""

    items: list[AdminPluginApiPermissionOut]


class AdminAuditEntryOut(BaseModel):
    id: int
    user_id: int | None
    actor_type: AdminActorType
    action: str
    target_type: str | None
    target_id: int | None
    source: str | None
    ip: str | None
    user_agent: str | None
    detail: dict[str, Any]
    created_at: datetime


class AdminHistoryEntryOut(BaseModel):
    id: int
    resource_id: int
    version_no: int
    change_type: AdminHistoryChangeType
    source: AdminHistorySource
    actor_type: AdminActorType
    actor_id: int | None
    client_info: str | None
    restored_from: int | None
    created_at: datetime
    etag: str | None
    href: str
    uid: str | None
    component_type: AdminComponentType
    kind: AdminResourceKind | None
    collection_id: int
    collection_type: AdminCollectionKind
    collection_name: str
    owner_user_id: int
    owner_username: str
    title: str | None
    deleted: bool


class AdminHistoryRestoreOut(BaseModel):
    id: int
    href: str
    etag: str
    uid: str | None = None


class AdminCollectionOut(BaseModel):
    id: int
    user_id: int
    owner_username: str
    type: AdminCollectionKind
    slug: str
    name: str
    description: str | None
    color: str | None
    display_order: int
    source_type: AdminCollectionSource
    supported_components: list[str]
    calendar_timezone: str | None
    writable: bool
    sync_seq: int
    dav_url: str
    compat_url: str
    resource_count: int
    created_at: datetime
    deleted_at: datetime | None


type AdminSyncRunOutcome = Literal["success", "failure", "incomplete"]


class AdminResourceOut(BaseModel):
    """管理端单资源查看。raw_ical / raw_vcard 是库内原文，不重新序列化。"""

    id: int
    collection_id: int
    href: str
    uid: str | None
    component_type: AdminComponentType
    content_type: str
    etag: str
    version_count: int
    raw_ical: str | None
    raw_vcard: str | None
    size_bytes: int
    source_type: AdminCollectionSource
    deleted_at: datetime | None


class AdminSyncRunOut(BaseModel):
    id: int
    source_id: int
    started_at: datetime
    finished_at: datetime
    outcome: AdminSyncRunOutcome
    created_count: int
    updated_count: int
    deleted_count: int
    error: str | None


class DavRequestLogOut(BaseModel):
    """DAV 调试请求日志。body 已按 64KiB 截断；不含 Authorization。"""

    id: int
    user_id: int | None
    method: str
    path: str
    depth: str | None
    status_code: int
    duration_ms: int
    request_body: str
    response_body: str
    user_agent: str | None
    created_at: datetime


type AdminDavClientProfile = Literal["apple", "korganizer", "android_generic", "legacy", "default"]


class AdminDavClientOut(BaseModel):
    """按 User-Agent 聚合的 DAV 访问。``client_profile`` 来自现有 matcher，不入库。"""

    user_agent: str
    request_count: int
    last_seen_at: datetime
    client_profile: AdminDavClientProfile


class AdminRateLimitLockOut(BaseModel):
    """本进程限流器当前锁定的 identity。多 worker 时不完整。"""

    identity: str
    locked_until: datetime
