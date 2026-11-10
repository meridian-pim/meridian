"""管理接口：系统状态、配置注册表、后台任务、用户与凭证、审计、全局历史、集合、资源原文、同步运行历史、DAV 调试日志、客户端访问聚合、限流锁定。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, cast

from fastapi import APIRouter, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncEngine

from meridian.api.deps import ApiAdmin, ApiSession, client_ip, rest_write_meta
from meridian.api.pagination import clamp_limit, decode_cursor, encode_cursor
from meridian.api.schemas.admin import (
    AdminActorType,
    AdminAuditEntryOut,
    AdminBuildOut,
    AdminCollectionKind,
    AdminCollectionOut,
    AdminCollectionSource,
    AdminComponentType,
    AdminCountsOut,
    AdminDatabaseOut,
    AdminDavClientOut,
    AdminDavClientProfile,
    AdminDavCredentialCreatedOut,
    AdminDavCredentialCreateIn,
    AdminDavCredentialOut,
    AdminDavCredentialPatchIn,
    AdminHistoryChangeType,
    AdminHistoryEntryOut,
    AdminHistoryRestoreOut,
    AdminHistorySource,
    AdminJobDescriptorOut,
    AdminJobEnqueueIn,
    AdminJobQueueCountsOut,
    AdminJobQueueItemOut,
    AdminJobRunOut,
    AdminJobRunPageOut,
    AdminJobsOut,
    AdminMcpTokenCreatedOut,
    AdminMcpTokenCreateIn,
    AdminMcpTokenOut,
    AdminMcpTokenPatchIn,
    AdminMigrationsOut,
    AdminPasswordResetIn,
    AdminPluginApiPermissionOut,
    AdminPluginApiPermissionsOut,
    AdminPluginApiTokenCreatedOut,
    AdminPluginApiTokenCreateIn,
    AdminPluginApiTokenOut,
    AdminRateLimitLockOut,
    AdminResourceKind,
    AdminResourceOut,
    AdminRestartIn,
    AdminRestartOut,
    AdminServerConfigOut,
    AdminSettingOut,
    AdminSettingsOut,
    AdminSettingsPatchIn,
    AdminSyncRunOut,
    AdminSyncRunOutcome,
    AdminSystemOut,
    AdminUserCreateIn,
    AdminUserOut,
    AdminUserPatchIn,
    AdminWidgetTokenCreatedOut,
    AdminWidgetTokenCreateIn,
    AdminWidgetTokenOut,
    DavRequestLogOut,
)
from meridian.api.schemas.common import PageOut
from meridian.core.config import Settings
from meridian.core.errors import (
    InvalidJobError,
    InvalidPayloadError,
    NotFoundError,
    PermissionDeniedError,
    UnknownJobError,
)
from meridian.core.job_registry import JOBS, JobDescriptor
from meridian.core.logging import get_logger
from meridian.core.rate_limit import list_locked_identities
from meridian.core.settings_registry import REGISTRY
from meridian.core.urls import join_public_url
from meridian.dav.client_stats import flush_client_stats_into
from meridian.dav.compat.profiles import match_profile
from meridian.dav.paths import COMPAT_ROOT, DAV_ROOT, collection_path
from meridian.db.models.jobs import JobQueueItem, JobRun
from meridian.db.models.plugin_api_token import PluginApiToken
from meridian.db.models.user import User
from meridian.db.types import JobRunStatus, JobState, JobTrigger
from meridian.domain.app_settings.build_info import BUILD_TIME
from meridian.domain.app_settings.redact import is_secret_setting_key
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.app_settings.service import (
    AppSettingsService,
    SettingEntry,
    SettingPatch,
    pending_restart_keys,
)
from meridian.domain.app_settings.system import SystemInfoService
from meridian.domain.app_settings.version_info import get_version_info
from meridian.domain.audit.service import AuditService
from meridian.domain.collections.service import CollectionService
from meridian.domain.dav_clients.service import DavClientStatsService
from meridian.domain.dav_debug.service import DavRequestLogService
from meridian.domain.external_sources.runs import ExternalSyncRunService
from meridian.domain.history.service import GlobalHistoryRow, HistoryService
from meridian.domain.jobs.schedule import job_enabled, next_run_at
from meridian.domain.jobs.service import JobService
from meridian.domain.mcp_tokens.schemas import encode_crockford, mcp_token_prefix
from meridian.domain.mcp_tokens.service import McpTokenService
from meridian.domain.plugin_api_tokens.service import (
    PluginApiTokenService,
    plugin_api_token_prefix,
    registered_plugin_api_permissions,
)
from meridian.domain.resources.service import ResourceService
from meridian.domain.users.service import UNSET, DavCredentialListItem, UserListItem, UserService
from meridian.domain.widget_tokens.schemas import widget_token_prefix
from meridian.domain.widget_tokens.service import WidgetTokenService

log = get_logger(__name__)

router = APIRouter(prefix="/admin", tags=["admin"])

_RESTART_JOB = "system.restart"


def _ensure_jobs_registered() -> None:
    import meridian.jobs.tasks  # noqa: F401


def _setting_scalar(value: object) -> bool | int | str:
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        return value
    return str(value)


def _setting_out(entry: SettingEntry) -> AdminSettingOut:
    descriptor = REGISTRY.get(entry.key)
    secret = is_secret_setting_key(entry.key)
    value: bool | int | str | None
    default: bool | int | str | None
    if secret:
        value = None
        default = None
    else:
        value = _setting_scalar(entry.value)
        default = _setting_scalar(entry.default)
    choices = descriptor.choices
    return AdminSettingOut(
        key=entry.key,
        group=entry.group,
        value=value,
        default=default,
        type=str(entry.type),
        allowed_values=None if choices is None else list(choices),
        minimum=descriptor.minimum,
        maximum=descriptor.maximum,
        description=entry.description,
        notes=entry.notes,
        restart_required=entry.restart_required,
        on_change=str(entry.on_change),
        overridden=entry.overridden,
        takes_effect_immediately=entry.takes_effect_immediately,
        secret=secret,
    )


def _settings_out(entries: list[SettingEntry], runtime: RuntimeSettings) -> AdminSettingsOut:
    return AdminSettingsOut(
        items=[_setting_out(entry) for entry in entries],
        pending_restart=pending_restart_keys(runtime),
    )


def _run_out(run: JobRun) -> AdminJobRunOut:
    return AdminJobRunOut(
        id=run.id,
        job_name=run.job_name,
        queue_id=run.queue_id,
        trigger=run.trigger,
        status=run.status,
        attempt=run.attempt,
        started_at=run.started_at,
        finished_at=run.finished_at,
        duration_ms=run.duration_ms,
        heartbeat_at=run.heartbeat_at,
        progress=dict(run.progress),
        checkpoint=None if run.checkpoint is None else dict(run.checkpoint),
        stats=dict(run.stats),
        error=run.error,
        actor_id=run.actor_id,
        worker_id=run.worker_id,
    )


def _queue_item_out(item: JobQueueItem) -> AdminJobQueueItemOut:
    return AdminJobQueueItemOut(
        id=item.id,
        job_name=item.job_name,
        state=item.state,
        payload=dict(item.payload),
        dedupe_key=item.dedupe_key,
        after_queue_id=item.after_queue_id,
        priority=item.priority,
        run_after=item.run_after,
        attempts=item.attempts,
        max_attempts=item.max_attempts,
        locked_by=item.locked_by,
        locked_at=item.locked_at,
        cancel_requested_at=item.cancel_requested_at,
        waiting_reason=item.waiting_reason,
        last_error=item.last_error,
        enqueued_by=item.enqueued_by,
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


def _hidden_names(*, include_hidden: bool) -> tuple[str, ...] | None:
    if include_hidden:
        return None
    names = tuple(item.name for item in JOBS.descriptors(include_hidden=True) if item.hidden)
    return names or None


def _job_is_hidden(job_name: str) -> bool:
    try:
        return JOBS.get(job_name).hidden
    except UnknownJobError:
        return False


def _job_descriptors(job_name: str | None, *, include_hidden: bool) -> list[JobDescriptor]:
    if job_name is not None:
        try:
            descriptor = JOBS.get(job_name)
        except UnknownJobError:
            return []
        if descriptor.hidden and not include_hidden:
            return []
        return [descriptor]
    return list(JOBS.descriptors(include_hidden=include_hidden))


def _parse_queue_state(raw: str | None) -> str | None:
    if raw is None:
        return None
    try:
        return JobState(raw).value
    except ValueError:
        return None


def _parse_run_status(raw: str | None) -> str | None:
    if raw is None:
        return None
    try:
        return JobRunStatus(raw).value
    except ValueError:
        return None


def _queue_cursor_id(cursor: str | None) -> int | None:
    payload = decode_cursor(cursor)
    if payload is None:
        return None
    raw_id = payload.get("id")
    if not isinstance(raw_id, int) or isinstance(raw_id, bool):
        raise InvalidPayloadError("非法 cursor")
    return raw_id


def _runs_cursor_key(cursor: str | None) -> tuple[datetime, int] | None:
    payload = decode_cursor(cursor)
    if payload is None:
        return None
    raw_started = payload.get("started_at")
    raw_id = payload.get("id")
    if not isinstance(raw_started, str) or not isinstance(raw_id, int) or isinstance(raw_id, bool):
        raise InvalidPayloadError("非法 cursor")
    try:
        started_at = datetime.fromisoformat(raw_started)
    except ValueError as exc:
        raise InvalidPayloadError("非法 cursor") from exc
    return started_at, raw_id


def _split_page[T](rows: list[T], limit: int) -> tuple[list[T], bool]:
    if len(rows) > limit:
        return rows[:limit], True
    return rows, False


async def _audit_job(
    request: Request,
    session: ApiSession,
    user: Any,
    *,
    action: str,
    queue_id: int,
    job_name: str,
    extra: dict[str, Any] | None = None,
) -> None:
    detail: dict[str, Any] = {"queue_id": queue_id, "job_name": job_name}
    if extra:
        detail.update(extra)
    await AuditService().record(
        session,
        action=action,
        actor_type="user",
        user_id=user.id,
        source="rest",
        target_type="job_queue",
        target_id=queue_id,
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
        detail=detail,
    )


@router.get("/system", summary="系统状态", response_model=AdminSystemOut)
async def admin_system(request: Request, session: ApiSession, user: ApiAdmin) -> AdminSystemOut:
    del user
    runtime: RuntimeSettings = request.state.runtime
    settings = cast(Settings, request.app.state.settings)
    engine = cast(AsyncEngine, request.app.state.engine)
    info = SystemInfoService()
    database = await info.database_info(session, engine=engine)
    migrations = await info.migration_info(session)
    counts = await info.data_counts(session)
    ver = get_version_info()
    return AdminSystemOut(
        name="meridian",
        version=ver.version,
        base_url=join_public_url(runtime.server.base_url),
        pending_restart=pending_restart_keys(runtime),
        restart_strategy=settings.restart_strategy,
        started_at=request.app.state.started_at,
        server_config=AdminServerConfigOut(
            database_configured=bool(settings.database_url),
            app_secret_configured=bool(settings.app_secret),
            auto_migrate=settings.auto_migrate,
            scheduler_enabled=settings.scheduler_enabled,
            db_preflight=settings.db_preflight,
            log_level=settings.log_level,
            log_format=settings.log_format,
            dev_watermark=settings.dev_watermark,
            plugins_directory_configured=settings.meridian_plugins_dir is not None,
        ),
        database=AdminDatabaseOut(
            server_version=database.server_version,
            pool_size=database.pool_size,
            checked_out=database.checked_out,
            size_bytes=database.size_bytes,
        ),
        migrations=AdminMigrationsOut(
            current=migrations.current,
            head=migrations.head,
            behind=migrations.behind,
        ),
        counts=AdminCountsOut(
            users=counts.users,
            active_users=counts.active_users,
            administrators=counts.administrators,
            resources=counts.resources,
            tombstones=counts.tombstones,
            resource_versions=counts.resource_versions,
            collections=counts.collections,
            vevent=counts.vevent,
            vtodo=counts.vtodo,
            vcard=counts.vcard,
            vjournal=counts.vjournal,
        ),
        build=AdminBuildOut(
            git_commit=ver.commit_id,
            build_time=BUILD_TIME,
            commit_offset=ver.commit_offset,
        ),
    )


@router.get("/settings", summary="配置注册表", response_model=AdminSettingsOut)
async def admin_list_settings(session: ApiSession, user: ApiAdmin) -> AdminSettingsOut:
    del user
    service = AppSettingsService()
    entries = await service.list_current(session)
    runtime = await service.get_snapshot(session)
    return _settings_out(entries, runtime)


@router.patch("/settings", summary="写入配置注册表", response_model=AdminSettingsOut)
async def admin_patch_settings(
    body: AdminSettingsPatchIn,
    session: ApiSession,
    user: ApiAdmin,
) -> AdminSettingsOut:
    service = AppSettingsService()
    snapshot = await service.set_many(
        session,
        [SettingPatch(key=item.key, value=item.value, unset=item.unset) for item in body.items],
        actor_id=user.id,
        apply=body.apply,
        source="rest",
    )
    entries = await service.list_current(session)
    return _settings_out(entries, snapshot)


@router.get("/jobs", summary="任务描述符、队列与运行历史", response_model=AdminJobsOut)
async def admin_list_jobs(
    request: Request,
    session: ApiSession,
    user: ApiAdmin,
    job: str | None = Query(default=None),
    state: str | None = Query(default=None),
    status: str | None = Query(default=None),
    include_hidden: bool = Query(default=False),
    limit: int | None = Query(default=None),
    cursor: str | None = Query(default=None),
    runs_cursor: str | None = Query(default=None),
) -> AdminJobsOut:
    del user
    _ensure_jobs_registered()
    runtime: RuntimeSettings = request.state.runtime
    page_size = clamp_limit(limit)
    queue_state = _parse_queue_state(state)
    run_status = _parse_run_status(status)
    # state 只滤队列，status 只滤 runs；不要把 state 回退成 run status
    # （管理页有独立筛选项，「状态=全部」时不应被队列 state 收窄）。
    if state is not None and queue_state is None:
        raise InvalidPayloadError("非法任务状态", state=state)
    if status is not None and run_status is None:
        raise InvalidPayloadError("非法运行状态", status=status)

    descriptors = _job_descriptors(job, include_hidden=include_hidden)
    exclude = _hidden_names(include_hidden=include_hidden)
    jobs = JobService()
    latest = await jobs.latest_runs_by_name(session, names=[item.name for item in descriptors])
    queue_rows = await jobs.list_queue_page(
        session,
        job_name=job,
        state=queue_state,
        exclude_names=exclude,
        before_id=_queue_cursor_id(cursor),
        limit=page_size + 1,
    )
    run_rows = await jobs.list_runs_page(
        session,
        job_name=job,
        status=run_status,
        exclude_names=exclude,
        before=_runs_cursor_key(runs_cursor),
        limit=page_size + 1,
    )
    queue_page, queue_more = _split_page(queue_rows, page_size)
    runs_page, runs_more = _split_page(run_rows, page_size)
    counts = await jobs.count_queue_by_state(session, job_name=job)
    next_cursor = None
    if queue_more and queue_page:
        next_cursor = encode_cursor({"id": queue_page[-1].id})
    runs_next = None
    if runs_more and runs_page:
        last_run = runs_page[-1]
        runs_next = encode_cursor(
            {"started_at": last_run.started_at.isoformat(), "id": last_run.id}
        )
    return AdminJobsOut(
        descriptors=[
            AdminJobDescriptorOut(
                name=item.name,
                title=item.title,
                description=item.description,
                hidden=item.hidden,
                resumable=item.resumable,
                default_cron=item.default_cron,
                default_interval_seconds=item.default_interval_seconds,
                timeout_seconds=item.timeout_seconds,
                max_attempts=item.max_attempts,
                parallel=item.parallel,
                max_concurrent_runs=item.max_concurrent_runs,
                after=item.after,
                after_condition=item.after_condition,
                enabled=job_enabled(item, runtime),
                last_run=None if latest.get(item.name) is None else _run_out(latest[item.name]),
                next_run_at=next_run_at(item, runtime),
            )
            for item in descriptors
        ],
        queue_counts=AdminJobQueueCountsOut(
            pending=counts.get(JobState.PENDING, 0),
            waiting=counts.get(JobState.WAITING, 0),
            running=counts.get(JobState.RUNNING, 0),
            done=counts.get(JobState.DONE, 0),
            failed=counts.get(JobState.FAILED, 0),
            cancelled=counts.get(JobState.CANCELLED, 0),
        ),
        items=[_queue_item_out(item) for item in queue_page],
        next_cursor=next_cursor,
        runs=AdminJobRunPageOut(
            items=[_run_out(item) for item in runs_page],
            next_cursor=runs_next,
        ),
    )


@router.post("/jobs", summary="入队一个任务", response_model=AdminJobQueueItemOut)
async def admin_enqueue_job(
    body: AdminJobEnqueueIn,
    request: Request,
    session: ApiSession,
    user: ApiAdmin,
) -> AdminJobQueueItemOut:
    _ensure_jobs_registered()
    if body.name == _RESTART_JOB:
        raise InvalidJobError("重启进程请使用 POST /api/v1/admin/restart")
    payload: dict[str, object] | None = None if body.payload is None else dict(body.payload)
    item = await JobService().enqueue(
        session,
        body.name,
        payload=payload,
        trigger=JobTrigger.MANUAL,
        dedupe_key=body.dedupe_key or f"manual:{body.name}",
        actor_id=user.id,
        enqueued_by=f"user:{user.id}",
    )
    await _audit_job(
        request,
        session,
        user,
        action="jobs.enqueue",
        queue_id=item.id,
        job_name=item.job_name,
        extra={"dedupe_key": item.dedupe_key},
    )
    return _queue_item_out(item)


@router.post(
    "/jobs/{queue_id}/cancel",
    summary="取消队列项",
    response_model=AdminJobQueueItemOut,
)
async def admin_cancel_job(
    queue_id: int,
    request: Request,
    session: ApiSession,
    user: ApiAdmin,
) -> AdminJobQueueItemOut:
    _ensure_jobs_registered()
    item = await JobService().request_cancel(session, queue_id)
    await _audit_job(
        request,
        session,
        user,
        action="jobs.cancel",
        queue_id=item.id,
        job_name=item.job_name,
        extra={"state": item.state},
    )
    return _queue_item_out(item)


@router.post(
    "/jobs/{queue_id}/retry",
    summary="重试终态队列项",
    response_model=AdminJobQueueItemOut,
)
async def admin_retry_job(
    queue_id: int,
    request: Request,
    session: ApiSession,
    user: ApiAdmin,
) -> AdminJobQueueItemOut:
    _ensure_jobs_registered()
    item = await JobService().retry(session, queue_id)
    await _audit_job(
        request,
        session,
        user,
        action="jobs.retry",
        queue_id=item.id,
        job_name=item.job_name,
        extra={"state": item.state},
    )
    return _queue_item_out(item)


@router.get(
    "/jobs/runs/{run_id}",
    summary="单次运行详情",
    response_model=AdminJobRunOut,
)
async def admin_get_job_run(
    run_id: int,
    session: ApiSession,
    user: ApiAdmin,
    include_hidden: bool = Query(
        default=False,
        description="与列表一致：默认对 hidden 任务返回 404；true 时允许查看",
    ),
) -> AdminJobRunOut:
    del user
    _ensure_jobs_registered()
    run = await JobService().get_run(session, run_id)
    # Hidden visibility matches GET /jobs include_hidden (default hide → 404).
    if not include_hidden and _job_is_hidden(run.job_name):
        raise NotFoundError("运行记录不存在", run_id=run_id)
    return _run_out(run)


@router.get(
    "/jobs/queue/{queue_id}",
    summary="队列项详情",
    response_model=AdminJobQueueItemOut,
)
async def admin_get_job_queue_item(
    queue_id: int,
    session: ApiSession,
    user: ApiAdmin,
    include_hidden: bool = Query(
        default=False,
        description="与列表一致：默认对 hidden 任务返回 404；true 时允许查看",
    ),
) -> AdminJobQueueItemOut:
    del user
    _ensure_jobs_registered()
    item = await JobService().get_queue_item(session, queue_id)
    # Hidden visibility matches GET /jobs include_hidden (default hide → 404).
    if not include_hidden and _job_is_hidden(item.job_name):
        raise NotFoundError("队列项不存在", queue_id=queue_id)
    return _queue_item_out(item)


@router.post("/restart", summary="入队 system.restart 以重启本进程", response_model=AdminRestartOut)
async def admin_restart(
    body: AdminRestartIn,
    request: Request,
    session: ApiSession,
    user: ApiAdmin,
) -> AdminRestartOut:
    del body
    _ensure_jobs_registered()
    strategy = str(request.app.state.settings.restart_strategy)
    item = await JobService().enqueue(
        session,
        _RESTART_JOB,
        trigger=JobTrigger.MANUAL,
        dedupe_key=_RESTART_JOB,
        max_attempts=1,
        actor_id=user.id,
        enqueued_by=f"user:{user.id}",
    )
    await _audit_job(
        request,
        session,
        user,
        action="jobs.restart",
        queue_id=item.id,
        job_name=item.job_name,
        extra={"restart_strategy": strategy},
    )
    log.warning(
        "meridian.admin.restart_enqueued",
        user_id=user.id,
        queue_id=item.id,
        restart_strategy=strategy,
    )
    return AdminRestartOut(
        queue_id=item.id,
        job_name=item.job_name,
        state=item.state,
        restart_strategy=strategy,
    )


_COMPONENT_TO_KIND: dict[str, AdminResourceKind] = {
    "VEVENT": "event",
    "VTODO": "task",
    "VCARD": "contact",
}


def _time_id_cursor(
    cursor: str | None, *, time_key: str = "created_at"
) -> tuple[datetime, int] | None:
    payload = decode_cursor(cursor)
    if payload is None:
        return None
    raw_created = payload.get(time_key)
    raw_id = payload.get("id")
    if not isinstance(raw_created, str) or not isinstance(raw_id, int) or isinstance(raw_id, bool):
        raise InvalidPayloadError("非法 cursor")
    try:
        created_at = datetime.fromisoformat(raw_created)
    except ValueError as exc:
        raise InvalidPayloadError("非法 cursor") from exc
    return created_at, raw_id


def _dav_display_id(credential_id: int) -> str:
    """DAV 应用密码的短标识。

    注意它**不是**密码的前缀：密码是 ``secrets.token_urlsafe(24)``，与这个串没有
    任何公共部分。MCP 令牌的 ``prefix`` 才是真前缀（令牌形如 ``mrd_<id>_<secret>``）。
    两者字段名不同就是为了避免管理端把这串当成「密码开头」显示给用户。
    """
    return f"dav_{encode_crockford(credential_id)}"


def _user_out(item: UserListItem) -> AdminUserOut:
    user = item.user
    return AdminUserOut(
        id=user.id,
        username=user.username,
        display_name=user.display_name,
        email=user.email,
        is_admin=user.is_admin,
        is_active=user.is_active,
        default_tzid=user.default_tzid,
        week_start=user.week_start,
        created_at=user.created_at,
        dav_credential_count=item.dav_credential_count,
        mcp_token_count=item.mcp_token_count,
    )


async def _user_out_from_row(session: ApiSession, user: User) -> AdminUserOut:
    dav_n, mcp_n = await UserService().counts_for(session, user.id)
    return _user_out(UserListItem(user=user, dav_credential_count=dav_n, mcp_token_count=mcp_n))


def _dav_out(item: DavCredentialListItem) -> AdminDavCredentialOut:
    row = item.credential
    return AdminDavCredentialOut(
        id=row.id,
        user_id=row.user_id,
        username=item.username,
        label=row.label,
        display_id=_dav_display_id(row.id),
        created_at=row.created_at,
        last_used_at=row.last_used_at,
        last_user_agent=row.last_user_agent,
        revoked_at=row.revoked_at,
        show_original=row.show_original,
    )


def _dav_created_out(item: DavCredentialListItem, password: str) -> AdminDavCredentialCreatedOut:
    base = _dav_out(item)
    return AdminDavCredentialCreatedOut.model_validate({**base.model_dump(), "password": password})


def _mcp_out(row: Any, username: str) -> AdminMcpTokenOut:
    return AdminMcpTokenOut(
        id=row.id,
        user_id=row.user_id,
        username=username,
        label=row.label,
        prefix=mcp_token_prefix(row.id),
        created_at=row.created_at,
        last_used_at=row.last_used_at,
        revoked_at=row.revoked_at,
        show_original=row.show_original,
    )


def _widget_out(row: Any, username: str) -> AdminWidgetTokenOut:
    return AdminWidgetTokenOut(
        id=row.id,
        user_id=row.user_id,
        username=username,
        label=row.label,
        prefix=widget_token_prefix(row.id),
        allowed_cidrs=row.allowed_cidrs,
        created_at=row.created_at,
        last_used_at=row.last_used_at,
        revoked_at=row.revoked_at,
    )


def _audit_out(row: Any) -> AdminAuditEntryOut:
    ip = row.ip
    return AdminAuditEntryOut(
        id=row.id,
        user_id=row.user_id,
        actor_type=row.actor_type,
        action=row.action,
        target_type=row.target_type,
        target_id=row.target_id,
        source=row.source,
        ip=None if ip is None else str(ip),
        user_agent=row.user_agent,
        detail=dict(row.detail or {}),
        created_at=row.created_at,
    )


def _dav_request_out(row: Any) -> DavRequestLogOut:
    return DavRequestLogOut(
        id=row.id,
        user_id=row.user_id,
        method=row.method,
        path=row.path,
        depth=row.depth,
        status_code=row.status_code,
        duration_ms=row.duration_ms,
        request_body=row.request_body,
        response_body=row.response_body,
        user_agent=row.user_agent,
        created_at=row.created_at,
    )


def _dav_client_out(row: Any) -> AdminDavClientOut:
    profile = match_profile(row.user_agent or None)
    return AdminDavClientOut(
        user_agent=row.user_agent,
        request_count=int(row.request_count),
        last_seen_at=row.last_seen_at,
        client_profile=cast(AdminDavClientProfile, profile),
    )


def _ua_cursor(cursor: str | None) -> tuple[datetime, str] | None:
    payload = decode_cursor(cursor)
    if payload is None:
        return None
    raw_seen = payload.get("last_seen_at")
    user_agent = payload.get("user_agent")
    if not isinstance(raw_seen, str) or not isinstance(user_agent, str):
        raise InvalidPayloadError("非法 cursor")
    try:
        last_seen_at = datetime.fromisoformat(raw_seen)
    except ValueError as exc:
        raise InvalidPayloadError("非法 cursor") from exc
    return last_seen_at, user_agent


def _lock_cursor(cursor: str | None) -> tuple[datetime, str] | None:
    payload = decode_cursor(cursor)
    if payload is None:
        return None
    raw_until = payload.get("locked_until")
    identity = payload.get("identity")
    if not isinstance(raw_until, str) or not isinstance(identity, str):
        raise InvalidPayloadError("非法 cursor")
    try:
        locked_until = datetime.fromisoformat(raw_until)
    except ValueError as exc:
        raise InvalidPayloadError("非法 cursor") from exc
    return locked_until, identity


def _history_out(row: GlobalHistoryRow) -> AdminHistoryEntryOut:
    version = row.version
    component = cast(AdminComponentType, row.component_type)
    source = cast(AdminHistorySource, version.source)
    change_type = cast(AdminHistoryChangeType, version.change_type)
    actor_type = cast(AdminActorType, version.actor_type)
    collection_type = cast(AdminCollectionKind, row.collection_type)
    return AdminHistoryEntryOut(
        id=version.id,
        resource_id=version.resource_id,
        version_no=version.version_no,
        change_type=change_type,
        source=source,
        actor_type=actor_type,
        actor_id=version.actor_id,
        client_info=version.client_info,
        restored_from=version.restored_from,
        created_at=version.created_at,
        etag=version.etag,
        href=row.href,
        uid=row.uid,
        component_type=component,
        kind=_COMPONENT_TO_KIND.get(row.component_type),
        collection_id=row.collection_id,
        collection_type=collection_type,
        collection_name=row.collection_name,
        owner_user_id=row.owner_user_id,
        owner_username=row.owner_username,
        title=row.title,
        deleted=row.resource_deleted,
    )


def _collection_out(row: Any, *, base_url: str) -> AdminCollectionOut:
    collection = row.collection
    home = "calendars" if collection.type == "calendar" else "addressbooks"
    dav = collection_path(row.owner_username, collection.slug, home=home, root=DAV_ROOT)
    compat = collection_path(row.owner_username, collection.slug, home=home, root=COMPAT_ROOT)
    return AdminCollectionOut(
        id=collection.id,
        user_id=collection.user_id,
        owner_username=row.owner_username,
        type=cast(AdminCollectionKind, collection.type),
        slug=collection.slug,
        name=collection.name,
        description=collection.description,
        color=collection.color,
        display_order=collection.display_order,
        source_type=cast(AdminCollectionSource, collection.source_type),
        supported_components=list(collection.supported_components),
        calendar_timezone=collection.calendar_timezone,
        writable=collection.is_writable,
        sync_seq=collection.sync_seq,
        dav_url=join_public_url(base_url, dav),
        compat_url=join_public_url(base_url, compat),
        resource_count=row.resource_count,
        created_at=collection.created_at,
        deleted_at=collection.deleted_at,
    )


def _resource_out(resource: Any, version_count: int) -> AdminResourceOut:
    component = cast(AdminComponentType, resource.component_type)
    raw = resource.raw_data
    is_vcard = resource.component_type == "VCARD"
    return AdminResourceOut(
        id=resource.id,
        collection_id=resource.collection_id,
        href=resource.href,
        uid=resource.uid,
        component_type=component,
        content_type=resource.content_type,
        etag=resource.etag,
        version_count=version_count,
        raw_ical=None if is_vcard else raw,
        raw_vcard=raw if is_vcard else None,
        size_bytes=resource.size_bytes,
        source_type=cast(AdminCollectionSource, resource.source_type),
        deleted_at=resource.deleted_at,
    )


def _sync_run_out(row: Any) -> AdminSyncRunOut:
    return AdminSyncRunOut(
        id=row.id,
        source_id=row.source_id,
        started_at=row.started_at,
        finished_at=row.finished_at,
        outcome=cast(AdminSyncRunOutcome, row.outcome),
        created_count=row.created_count,
        updated_count=row.updated_count,
        deleted_count=row.deleted_count,
        error=row.error,
    )


async def _audit_admin(
    request: Request,
    session: ApiSession,
    user: Any,
    *,
    action: str,
    target_type: str | None = None,
    target_id: int | None = None,
    detail: dict[str, Any] | None = None,
) -> None:
    await AuditService().record(
        session,
        action=action,
        actor_type="user",
        user_id=user.id,
        source="rest",
        target_type=target_type,
        target_id=target_id,
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
        detail=detail or {},
    )


@router.get("/users", summary="用户列表", response_model=PageOut[AdminUserOut])
async def admin_list_users(
    session: ApiSession,
    user: ApiAdmin,
    limit: int | None = Query(default=None),
    cursor: str | None = Query(default=None),
    is_admin: bool | None = Query(default=None),
    is_active: bool | None = Query(default=None),
) -> PageOut[AdminUserOut]:
    del user
    page_size = clamp_limit(limit)
    rows = await UserService().list_page(
        session,
        before_id=_queue_cursor_id(cursor),
        limit=page_size + 1,
        is_admin=is_admin,
        is_active=is_active,
    )
    page, more = _split_page(rows, page_size)
    next_cursor = None
    if more and page:
        next_cursor = encode_cursor({"id": page[-1].user.id})
    return PageOut(items=[_user_out(item) for item in page], next_cursor=next_cursor)


@router.post("/users", summary="创建用户", response_model=AdminUserOut, status_code=201)
async def admin_create_user(
    body: AdminUserCreateIn,
    request: Request,
    session: ApiSession,
    user: ApiAdmin,
) -> AdminUserOut:
    runtime: RuntimeSettings = request.state.runtime
    created = await UserService().create_user(
        session,
        username=body.username,
        password=body.password,
        tzid=body.default_tzid or runtime.users.default_tzid,
        runtime=runtime,
        display_name=body.display_name,
        email=body.email,
        is_admin=body.is_admin,
        week_start=body.week_start,
    )
    await _audit_admin(
        request,
        session,
        user,
        action="users.create",
        target_type="user",
        target_id=created.id,
        detail={"username": created.username, "is_admin": created.is_admin},
    )
    return await _user_out_from_row(session, created)


@router.get("/users/{user_id}", summary="用户详情", response_model=AdminUserOut)
async def admin_get_user(user_id: int, session: ApiSession, user: ApiAdmin) -> AdminUserOut:
    del user
    target = await UserService().get(session, user_id)
    return await _user_out_from_row(session, target)


@router.patch("/users/{user_id}", summary="更新用户", response_model=AdminUserOut)
async def admin_patch_user(
    user_id: int,
    body: AdminUserPatchIn,
    request: Request,
    session: ApiSession,
    user: ApiAdmin,
) -> AdminUserOut:
    fields = body.model_fields_set
    if not fields:
        raise InvalidPayloadError("没有可更新的字段")
    if "is_admin" in fields and body.is_admin is None:
        raise InvalidPayloadError("is_admin 不能为空")
    if "is_active" in fields and body.is_active is None:
        raise InvalidPayloadError("is_active 不能为空")
    service = UserService()
    target = await service.get(session, user_id)
    previous_admin = target.is_admin
    updated = await service.admin_update(
        session,
        target,
        actor_id=user.id,
        display_name=body.display_name if "display_name" in fields else UNSET,
        email=body.email if "email" in fields else UNSET,
        default_tzid=body.default_tzid if "default_tzid" in fields else UNSET,
        week_start=body.week_start if "week_start" in fields else UNSET,
        is_admin=body.is_admin if "is_admin" in fields and body.is_admin is not None else UNSET,
        is_active=body.is_active if "is_active" in fields and body.is_active is not None else UNSET,
    )
    action = "users.admin_change" if updated.is_admin != previous_admin else "users.update"
    await _audit_admin(
        request,
        session,
        user,
        action=action,
        target_type="user",
        target_id=updated.id,
        detail={key: getattr(body, key) for key in sorted(fields)},
    )
    return await _user_out_from_row(session, updated)


@router.delete("/users/{user_id}", summary="删除用户", status_code=204)
async def admin_delete_user(
    user_id: int,
    request: Request,
    response: Response,
    session: ApiSession,
    user: ApiAdmin,
) -> Response:
    service = UserService()
    target = await service.get(session, user_id)
    await service.soft_delete(session, target, actor_id=user.id)
    await McpTokenService().revoke_all_for_user(session, target.id)
    await _audit_admin(
        request,
        session,
        user,
        action="users.delete",
        target_type="user",
        target_id=target.id,
        detail={"username": target.username},
    )
    response.status_code = 204
    return response


@router.post(
    "/users/{user_id}/password",
    summary="重置登录密码",
    response_model=AdminUserOut,
)
async def admin_reset_password(
    user_id: int,
    body: AdminPasswordResetIn,
    request: Request,
    session: ApiSession,
    user: ApiAdmin,
) -> AdminUserOut:
    service = UserService()
    target = await service.get(session, user_id)
    updated = await service.reset_password(session, target, new_password=body.password)
    await _audit_admin(
        request,
        session,
        user,
        action="users.password_reset",
        target_type="user",
        target_id=updated.id,
        detail={"username": updated.username},
    )
    return await _user_out_from_row(session, updated)


@router.get(
    "/dav-credentials",
    summary="DAV 应用密码列表",
    response_model=PageOut[AdminDavCredentialOut],
)
async def admin_list_dav_credentials(
    session: ApiSession,
    user: ApiAdmin,
    user_id: int | None = Query(default=None),
    include_revoked: bool = Query(default=True),
    limit: int | None = Query(default=None),
    cursor: str | None = Query(default=None),
) -> PageOut[AdminDavCredentialOut]:
    del user
    page_size = clamp_limit(limit)
    rows = await UserService().list_dav_credentials_page(
        session,
        user_id=user_id,
        include_revoked=include_revoked,
        before_id=_queue_cursor_id(cursor),
        limit=page_size + 1,
    )
    page, more = _split_page(rows, page_size)
    next_cursor = None
    if more and page:
        next_cursor = encode_cursor({"id": page[-1].credential.id})
    return PageOut(items=[_dav_out(item) for item in page], next_cursor=next_cursor)


@router.post(
    "/dav-credentials",
    summary="签发 DAV 应用密码",
    response_model=AdminDavCredentialCreatedOut,
    status_code=201,
)
async def admin_create_dav_credential(
    body: AdminDavCredentialCreateIn,
    request: Request,
    session: ApiSession,
    user: ApiAdmin,
) -> AdminDavCredentialCreatedOut:
    service = UserService()
    created = await service.create_dav_password_for_user(
        session, user_id=body.user_id, label=body.label, show_original=body.show_original
    )
    row = await service.get_dav_credential(session, created.id)
    target = await service.get(session, created.user_id)
    await _audit_admin(
        request,
        session,
        user,
        action="dav_credentials.issue",
        target_type="dav_credential",
        target_id=created.id,
        detail={"user_id": created.user_id, "label": created.label},
    )
    return _dav_created_out(
        DavCredentialListItem(credential=row, username=target.username),
        created.password,
    )


@router.delete(
    "/dav-credentials/{credential_id}",
    summary="吊销 DAV 应用密码",
    status_code=204,
)
async def admin_revoke_dav_credential(
    credential_id: int,
    request: Request,
    response: Response,
    session: ApiSession,
    user: ApiAdmin,
) -> Response:
    row = await UserService().revoke_dav_credential(session, credential_id)
    await _audit_admin(
        request,
        session,
        user,
        action="dav_credentials.revoke",
        target_type="dav_credential",
        target_id=row.id,
        detail={"user_id": row.user_id, "label": row.label},
    )
    response.status_code = 204
    return response


@router.patch(
    "/dav-credentials/{credential_id}",
    summary="更新 DAV 应用密码覆盖层视图",
    response_model=AdminDavCredentialOut,
)
async def admin_patch_dav_credential(
    credential_id: int,
    body: AdminDavCredentialPatchIn,
    request: Request,
    session: ApiSession,
    user: ApiAdmin,
) -> AdminDavCredentialOut:
    service = UserService()
    row = await service.update_dav_show_original(
        session, credential_id, show_original=body.show_original
    )
    target = await service.get(session, row.user_id)
    await _audit_admin(
        request,
        session,
        user,
        action="dav_credentials.update",
        target_type="dav_credential",
        target_id=row.id,
        detail={"show_original": body.show_original},
    )
    return _dav_out(DavCredentialListItem(credential=row, username=target.username))


@router.get(
    "/mcp-tokens",
    summary="MCP token 列表",
    response_model=PageOut[AdminMcpTokenOut],
)
async def admin_list_mcp_tokens(
    session: ApiSession,
    user: ApiAdmin,
    user_id: int | None = Query(default=None),
    include_revoked: bool = Query(default=True),
    limit: int | None = Query(default=None),
    cursor: str | None = Query(default=None),
) -> PageOut[AdminMcpTokenOut]:
    del user
    page_size = clamp_limit(limit)
    rows = await McpTokenService().list_page(
        session,
        user_id=user_id,
        include_revoked=include_revoked,
        before_id=_queue_cursor_id(cursor),
        limit=page_size + 1,
    )
    page, more = _split_page(rows, page_size)
    next_cursor = None
    if more and page:
        next_cursor = encode_cursor({"id": page[-1][0].id})
    return PageOut(
        items=[_mcp_out(token, username) for token, username in page],
        next_cursor=next_cursor,
    )


@router.post(
    "/mcp-tokens",
    summary="签发 MCP token",
    response_model=AdminMcpTokenCreatedOut,
    status_code=201,
)
async def admin_create_mcp_token(
    body: AdminMcpTokenCreateIn,
    request: Request,
    session: ApiSession,
    user: ApiAdmin,
) -> AdminMcpTokenCreatedOut:
    issued = await McpTokenService().issue_for_user(
        session, user_id=body.user_id, label=body.label, show_original=body.show_original
    )
    target = await UserService().get(session, issued.user_id)
    await _audit_admin(
        request,
        session,
        user,
        action="mcp_tokens.issue",
        target_type="mcp_token",
        target_id=issued.token_id,
        detail={"user_id": issued.user_id, "label": issued.label},
    )
    return AdminMcpTokenCreatedOut(
        id=issued.token_id,
        user_id=issued.user_id,
        username=target.username,
        label=issued.label,
        prefix=mcp_token_prefix(issued.token_id),
        created_at=issued.created_at,
        last_used_at=None,
        revoked_at=None,
        show_original=issued.show_original,
        token=issued.token,
    )


@router.delete(
    "/mcp-tokens/{token_id}",
    summary="吊销 MCP token",
    status_code=204,
)
async def admin_revoke_mcp_token(
    token_id: int,
    request: Request,
    response: Response,
    session: ApiSession,
    user: ApiAdmin,
) -> Response:
    row = await McpTokenService().revoke_by_id(session, token_id)
    await _audit_admin(
        request,
        session,
        user,
        action="mcp_tokens.revoke",
        target_type="mcp_token",
        target_id=row.id,
        detail={"user_id": row.user_id, "label": row.label},
    )
    response.status_code = 204
    return response


@router.patch(
    "/mcp-tokens/{token_id}",
    summary="更新 MCP token 覆盖层视图",
    response_model=AdminMcpTokenOut,
)
async def admin_patch_mcp_token(
    token_id: int,
    body: AdminMcpTokenPatchIn,
    request: Request,
    session: ApiSession,
    user: ApiAdmin,
) -> AdminMcpTokenOut:
    row = await McpTokenService().update_show_original(
        session, token_id, show_original=body.show_original
    )
    target = await UserService().get(session, row.user_id)
    await _audit_admin(
        request,
        session,
        user,
        action="mcp_tokens.update",
        target_type="mcp_token",
        target_id=row.id,
        detail={"show_original": body.show_original},
    )
    return _mcp_out(row, target.username)


@router.get(
    "/widget-tokens",
    summary="Widget token 列表",
    response_model=PageOut[AdminWidgetTokenOut],
)
async def admin_list_widget_tokens(
    session: ApiSession,
    user: ApiAdmin,
    user_id: int | None = Query(default=None),
    include_revoked: bool = Query(default=True),
    limit: int | None = Query(default=None),
    cursor: str | None = Query(default=None),
) -> PageOut[AdminWidgetTokenOut]:
    del user
    page_size = clamp_limit(limit)
    rows = await WidgetTokenService().list_page(
        session,
        user_id=user_id,
        include_revoked=include_revoked,
        before_id=_queue_cursor_id(cursor),
        limit=page_size + 1,
    )
    page, more = _split_page(rows, page_size)
    next_cursor = None
    if more and page:
        next_cursor = encode_cursor({"id": page[-1][0].id})
    return PageOut(
        items=[_widget_out(token, username) for token, username in page],
        next_cursor=next_cursor,
    )


@router.post(
    "/widget-tokens",
    summary="签发 widget token",
    response_model=AdminWidgetTokenCreatedOut,
    status_code=201,
)
async def admin_create_widget_token(
    body: AdminWidgetTokenCreateIn,
    request: Request,
    session: ApiSession,
    user: ApiAdmin,
) -> AdminWidgetTokenCreatedOut:
    issued = await WidgetTokenService().issue_for_user(
        session,
        user_id=body.user_id,
        label=body.label,
        allowed_cidrs=body.allowed_cidrs,
    )
    target = await UserService().get(session, issued.user_id)
    await _audit_admin(
        request,
        session,
        user,
        action="widget_tokens.issue",
        target_type="widget_token",
        target_id=issued.token_id,
        detail={
            "user_id": issued.user_id,
            "label": issued.label,
            "allowed_cidrs": issued.allowed_cidrs,
        },
    )
    return AdminWidgetTokenCreatedOut(
        id=issued.token_id,
        user_id=issued.user_id,
        username=target.username,
        label=issued.label,
        prefix=widget_token_prefix(issued.token_id),
        allowed_cidrs=issued.allowed_cidrs,
        created_at=issued.created_at,
        last_used_at=None,
        revoked_at=None,
        token=issued.token,
    )


@router.delete(
    "/widget-tokens/{token_id}",
    summary="吊销 widget token",
    status_code=204,
)
async def admin_revoke_widget_token(
    token_id: int,
    request: Request,
    response: Response,
    session: ApiSession,
    user: ApiAdmin,
) -> Response:
    row = await WidgetTokenService().revoke_by_id(session, token_id)
    await _audit_admin(
        request,
        session,
        user,
        action="widget_tokens.revoke",
        target_type="widget_token",
        target_id=row.id,
        detail={"user_id": row.user_id, "label": row.label},
    )
    response.status_code = 204
    return response


@router.get(
    "/plugin-api-permissions",
    summary="当前插件登记的 API 权限",
    response_model=AdminPluginApiPermissionsOut,
)
async def admin_list_plugin_api_permissions(
    user: ApiAdmin,
) -> AdminPluginApiPermissionsOut:
    """列出当前启用插件登记的 API 权限。"""
    del user
    return AdminPluginApiPermissionsOut(
        items=[
            AdminPluginApiPermissionOut(
                plugin_id=item.plugin_id,
                key=item.key,
                scope=item.scope,
                title=item.title,
                description=item.description,
            )
            for item in registered_plugin_api_permissions()
        ]
    )


def _plugin_api_token_out(row: PluginApiToken, username: str) -> AdminPluginApiTokenOut:
    """把插件 API Token 行映射为不含密钥的管理 DTO。"""
    return AdminPluginApiTokenOut(
        id=row.id,
        user_id=row.user_id,
        username=username,
        label=row.label,
        prefix=plugin_api_token_prefix(row.id),
        scopes=list(row.scopes),
        created_at=row.created_at,
        expires_at=row.expires_at,
        last_used_at=row.last_used_at,
        revoked_at=row.revoked_at,
    )


@router.get(
    "/plugin-api-tokens",
    summary="程序化插件客户端 Token 列表",
    response_model=PageOut[AdminPluginApiTokenOut],
)
async def admin_list_plugin_api_tokens(
    session: ApiSession,
    user: ApiAdmin,
    user_id: int | None = Query(default=None),
    include_revoked: bool = Query(default=True),
    limit: int | None = Query(default=None),
    cursor: str | None = Query(default=None),
) -> PageOut[AdminPluginApiTokenOut]:
    """分页列出插件 API Token 元数据，不返回密钥。"""
    del user
    page_size = clamp_limit(limit)
    rows = await PluginApiTokenService().list_page(
        session,
        user_id=user_id,
        include_revoked=include_revoked,
        before_id=_queue_cursor_id(cursor),
        limit=page_size + 1,
    )
    page, more = _split_page(rows, page_size)
    next_cursor = None
    if more and page:
        next_cursor = encode_cursor({"id": page[-1][0].id})
    return PageOut(
        items=[_plugin_api_token_out(token, username) for token, username in page],
        next_cursor=next_cursor,
    )


@router.post(
    "/plugin-api-tokens",
    summary="签发程序化插件客户端 Token",
    response_model=AdminPluginApiTokenCreatedOut,
    status_code=201,
)
async def admin_create_plugin_api_token(
    body: AdminPluginApiTokenCreateIn,
    request: Request,
    session: ApiSession,
    user: ApiAdmin,
) -> AdminPluginApiTokenCreatedOut:
    """为指定用户签发带权限范围的插件 API Token。"""
    issued = await PluginApiTokenService().issue_for_user(
        session,
        user_id=body.user_id,
        label=body.label,
        scopes=body.scopes,
        expires_at=body.expires_at,
    )
    target = await UserService().get(session, issued.user_id)
    await _audit_admin(
        request,
        session,
        user,
        action="plugin_api_tokens.issue",
        target_type="plugin_api_token",
        target_id=issued.token_id,
        detail={"user_id": issued.user_id, "label": issued.label, "scopes": list(issued.scopes)},
    )
    return AdminPluginApiTokenCreatedOut(
        id=issued.token_id,
        user_id=issued.user_id,
        username=target.username,
        label=issued.label,
        prefix=plugin_api_token_prefix(issued.token_id),
        scopes=list(issued.scopes),
        created_at=issued.created_at,
        expires_at=issued.expires_at,
        last_used_at=None,
        revoked_at=None,
        token=issued.token,
    )


@router.delete(
    "/plugin-api-tokens/{token_id}",
    summary="吊销程序化插件客户端 Token",
    status_code=204,
)
async def admin_revoke_plugin_api_token(
    token_id: int,
    request: Request,
    response: Response,
    session: ApiSession,
    user: ApiAdmin,
) -> Response:
    """吊销插件 API Token 并记录管理审计。"""
    row = await PluginApiTokenService().revoke_by_id(session, token_id)
    await _audit_admin(
        request,
        session,
        user,
        action="plugin_api_tokens.revoke",
        target_type="plugin_api_token",
        target_id=row.id,
        detail={"user_id": row.user_id, "label": row.label},
    )
    response.status_code = 204
    return response


@router.get("/audit", summary="审计日志", response_model=PageOut[AdminAuditEntryOut])
async def admin_list_audit(
    session: ApiSession,
    user: ApiAdmin,
    limit: int | None = Query(default=None),
    cursor: str | None = Query(default=None),
    action: str | None = Query(default=None),
    user_id: int | None = Query(default=None),
    actor_type: AdminActorType | None = Query(default=None),
    source: str | None = Query(default=None),
    target_type: str | None = Query(default=None),
    since: datetime | None = Query(default=None),
    until: datetime | None = Query(default=None),
) -> PageOut[AdminAuditEntryOut]:
    del user
    if since is not None and until is not None and until <= since:
        raise InvalidPayloadError("until 必须晚于 since")
    page_size = clamp_limit(limit)
    rows = await AuditService().list_page(
        session,
        before=_time_id_cursor(cursor),
        limit=page_size + 1,
        action=action,
        user_id=user_id,
        actor_type=actor_type,
        source=source,
        target_type=target_type,
        since=since,
        until=until,
    )
    page, more = _split_page(rows, page_size)
    next_cursor = None
    if more and page:
        last = page[-1]
        next_cursor = encode_cursor({"created_at": last.created_at.isoformat(), "id": last.id})
    return PageOut(items=[_audit_out(item) for item in page], next_cursor=next_cursor)


@router.get("/history", summary="全局历史", response_model=PageOut[AdminHistoryEntryOut])
async def admin_list_history(
    session: ApiSession,
    user: ApiAdmin,
    limit: int | None = Query(default=None),
    cursor: str | None = Query(default=None),
    source: AdminHistorySource | None = Query(default=None),
    change_type: AdminHistoryChangeType | None = Query(default=None),
    actor_id: int | None = Query(default=None),
    owner_user_id: int | None = Query(default=None),
    kind: AdminResourceKind | None = Query(default=None),
    since: datetime | None = Query(default=None),
    until: datetime | None = Query(default=None),
) -> PageOut[AdminHistoryEntryOut]:
    del user
    if since is not None and until is not None and until <= since:
        raise InvalidPayloadError("until 必须晚于 since")
    page_size = clamp_limit(limit)
    rows = await HistoryService().list_global_page(
        session,
        before=_time_id_cursor(cursor),
        limit=page_size + 1,
        source=source,
        change_type=change_type,
        actor_id=actor_id,
        owner_user_id=owner_user_id,
        kind=kind,
        since=since,
        until=until,
    )
    page, more = _split_page(rows, page_size)
    next_cursor = None
    if more and page:
        last = page[-1].version
        next_cursor = encode_cursor({"created_at": last.created_at.isoformat(), "id": last.id})
    return PageOut(items=[_history_out(item) for item in page], next_cursor=next_cursor)


@router.post(
    "/history/{resource_id}/{version_no}/restore",
    summary="回滚到指定版本",
    response_model=AdminHistoryRestoreOut,
)
async def admin_restore_history(
    resource_id: int,
    version_no: int,
    request: Request,
    session: ApiSession,
    user: ApiAdmin,
) -> AdminHistoryRestoreOut:
    runtime: RuntimeSettings = request.state.runtime
    result = await ResourceService(runtime).restore(
        session,
        resource_id=resource_id,
        version_no=version_no,
        meta=rest_write_meta(request, user),
    )
    await _audit_admin(
        request,
        session,
        user,
        action="history.restore",
        target_type="dav_resource",
        target_id=result.resource_id,
        detail={"version_no": version_no, "href": result.href},
    )
    return AdminHistoryRestoreOut(
        id=result.resource_id,
        href=result.href,
        etag=result.etag,
        uid=result.uid,
    )


@router.get(
    "/collections",
    summary="全部集合一览",
    response_model=PageOut[AdminCollectionOut],
)
async def admin_list_collections(
    request: Request,
    session: ApiSession,
    user: ApiAdmin,
    limit: int | None = Query(default=None),
    cursor: str | None = Query(default=None),
    user_id: int | None = Query(default=None),
    type: AdminCollectionKind | None = Query(default=None),
    source_type: AdminCollectionSource | None = Query(default=None),
    include_deleted: bool = Query(default=False),
) -> PageOut[AdminCollectionOut]:
    del user
    runtime: RuntimeSettings = request.state.runtime
    page_size = clamp_limit(limit)
    rows = await CollectionService().list_all_page(
        session,
        before_id=_queue_cursor_id(cursor),
        limit=page_size + 1,
        user_id=user_id,
        collection_type=type,
        source_type=source_type,
        include_deleted=include_deleted,
    )
    page, more = _split_page(rows, page_size)
    next_cursor = None
    if more and page:
        next_cursor = encode_cursor({"id": page[-1].collection.id})
    return PageOut(
        items=[_collection_out(item, base_url=runtime.server.dav_base_url) for item in page],
        next_cursor=next_cursor,
    )


@router.delete(
    "/collections/{collection_id}",
    summary="软删除集合及其存活资源",
    status_code=204,
)
async def admin_delete_collection(
    collection_id: int,
    request: Request,
    response: Response,
    session: ApiSession,
    user: ApiAdmin,
    force: bool = Query(default=False, description="删除插件只读集合时需确认"),
) -> Response:
    runtime: RuntimeSettings = request.state.runtime
    collection = await CollectionService().soft_delete(
        session,
        collection_id,
        runtime=runtime,
        meta=rest_write_meta(request, user),
        force=force,
    )
    await _audit_admin(
        request,
        session,
        user,
        action="collections.delete",
        target_type="dav_collection",
        target_id=collection.id,
        detail={"slug": collection.slug, "user_id": collection.user_id},
    )
    response.status_code = 204
    return response


@router.post(
    "/collections/{collection_id}/restore",
    summary="恢复已软删集合",
    response_model=AdminCollectionOut,
)
async def admin_restore_collection(
    collection_id: int,
    request: Request,
    session: ApiSession,
    user: ApiAdmin,
) -> AdminCollectionOut:
    runtime: RuntimeSettings = request.state.runtime
    restored = await CollectionService().restore(
        session,
        collection_id,
        runtime=runtime,
        meta=rest_write_meta(request, user),
    )
    await _audit_admin(
        request,
        session,
        user,
        action="collections.restore",
        target_type="dav_collection",
        target_id=restored.id,
        detail={"slug": restored.slug, "user_id": restored.user_id},
    )
    overview = await CollectionService().get_overview(session, restored.id)
    return _collection_out(overview, base_url=runtime.server.dav_base_url)


@router.get(
    "/resources/{resource_id}",
    summary="查看单个资源原文、ETag 与版本数",
    response_model=AdminResourceOut,
)
async def admin_get_resource(
    resource_id: int,
    request: Request,
    session: ApiSession,
    user: ApiAdmin,
) -> AdminResourceOut:
    runtime: RuntimeSettings = request.state.runtime
    resource = await ResourceService(runtime).get(session, resource_id)
    version_count = await HistoryService().count_versions(session, resource.id)
    await _audit_admin(
        request,
        session,
        user,
        action="resources.view",
        target_type="dav_resource",
        target_id=resource.id,
        detail={
            "collection_id": resource.collection_id,
            "href": resource.href,
            "component_type": resource.component_type,
        },
    )
    return _resource_out(resource, version_count)


@router.get(
    "/sync-runs",
    summary="外部同步运行历史",
    response_model=PageOut[AdminSyncRunOut],
)
async def admin_list_sync_runs(
    session: ApiSession,
    user: ApiAdmin,
    source_id: int | None = Query(default=None),
    outcome: AdminSyncRunOutcome | None = Query(default=None),
    limit: int | None = Query(default=None),
    cursor: str | None = Query(default=None),
) -> PageOut[AdminSyncRunOut]:
    del user
    page_size = clamp_limit(limit)
    rows = await ExternalSyncRunService().list_page(
        session,
        before=_time_id_cursor(cursor, time_key="started_at"),
        limit=page_size + 1,
        source_id=source_id,
        outcome=outcome,
    )
    page, more = _split_page(rows, page_size)
    next_cursor = None
    if more and page:
        last = page[-1]
        next_cursor = encode_cursor({"started_at": last.started_at.isoformat(), "id": last.id})
    return PageOut[AdminSyncRunOut](
        items=[_sync_run_out(item) for item in page], next_cursor=next_cursor
    )


@router.get(
    "/dav-requests",
    summary="DAV 调试请求日志",
    response_model=PageOut[DavRequestLogOut],
)
async def admin_list_dav_requests(
    request: Request,
    session: ApiSession,
    user: ApiAdmin,
    limit: int | None = Query(default=None),
    cursor: str | None = Query(default=None),
    user_id: int | None = Query(default=None),
    method: str | None = Query(default=None),
    status_code: int | None = Query(default=None),
    path: str | None = Query(default=None),
    since: datetime | None = Query(default=None),
    until: datetime | None = Query(default=None),
) -> PageOut[DavRequestLogOut]:
    del user
    runtime: RuntimeSettings = request.state.runtime
    if not runtime.dav.debug_log:
        raise PermissionDeniedError("DAV 调试日志未开启")
    if since is not None and until is not None and until <= since:
        raise InvalidPayloadError("until 必须晚于 since")
    page_size = clamp_limit(limit)
    rows = await DavRequestLogService().list_page(
        session,
        before=_time_id_cursor(cursor),
        limit=page_size + 1,
        user_id=user_id,
        method=method,
        status_code=status_code,
        path=path,
        since=since,
        until=until,
    )
    page, more = _split_page(rows, page_size)
    next_cursor = None
    if more and page:
        last = page[-1]
        next_cursor = encode_cursor({"created_at": last.created_at.isoformat(), "id": last.id})
    return PageOut[DavRequestLogOut](
        items=[_dav_request_out(item) for item in page], next_cursor=next_cursor
    )


@router.get(
    "/dav-clients",
    summary="按 User-Agent 聚合的 DAV 访问",
    response_model=PageOut[AdminDavClientOut],
)
async def admin_list_dav_clients(
    session: ApiSession,
    user: ApiAdmin,
    limit: int | None = Query(default=None),
    cursor: str | None = Query(default=None),
) -> PageOut[AdminDavClientOut]:
    del user
    await flush_client_stats_into(session)
    page_size = clamp_limit(limit)
    rows = await DavClientStatsService().list_page(
        session,
        before=_ua_cursor(cursor),
        limit=page_size + 1,
    )
    page, more = _split_page(rows, page_size)
    next_cursor = None
    if more and page:
        last = page[-1]
        next_cursor = encode_cursor(
            {"last_seen_at": last.last_seen_at.isoformat(), "user_agent": last.user_agent}
        )
    return PageOut[AdminDavClientOut](
        items=[_dav_client_out(item) for item in page], next_cursor=next_cursor
    )


@router.get(
    "/rate-limit-locks",
    summary="本进程当前锁定的登录 / 限流 identity",
    response_model=PageOut[AdminRateLimitLockOut],
)
async def admin_list_rate_limit_locks(
    user: ApiAdmin,
    limit: int | None = Query(default=None),
    cursor: str | None = Query(default=None),
) -> PageOut[AdminRateLimitLockOut]:
    del user
    page_size = clamp_limit(limit)
    items = [
        AdminRateLimitLockOut(identity=identity, locked_until=until)
        for identity, until in list_locked_identities()
    ]
    before = _lock_cursor(cursor)
    if before is not None:
        until, identity = before
        items = [
            item
            for item in items
            if item.locked_until < until
            or (item.locked_until == until and item.identity < identity)
        ]
    page, more = _split_page(items, page_size)
    next_cursor = None
    if more and page:
        last = page[-1]
        next_cursor = encode_cursor(
            {"locked_until": last.locked_until.isoformat(), "identity": last.identity}
        )
    return PageOut[AdminRateLimitLockOut](items=page, next_cursor=next_cursor)
