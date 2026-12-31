"""将独立进程插件接入已有的任务、设置、用户同步和设备令牌入口。"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.api.deps import ApiPluginPrincipal, ApiSession, require_plugin_scope
from meridian.core.errors import (
    ConflictError,
    InvalidPayloadError,
    NotFoundError,
    PermissionDeniedError,
)
from meridian.core.job_registry import JobDescriptor, JobRegistry
from meridian.core.logging import get_logger
from meridian.core.settings_registry import SettingDescriptor, SettingType
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.plugin_api_tokens.service import PluginApiTokenService
from meridian.domain.reminders.registry import ReminderProviderContext, registered_reminder_types
from meridian.jobs.context import JobContext
from meridian.plugins.context import LoadedPlugin, PluginContext, validate_visible_when_references
from meridian.plugins.declarations import (
    CATALOG_PERMISSIONS,
    Declaration,
    grant_key,
    read_declaration,
    register_settings,
)
from meridian.plugins.device import register_devices
from meridian.plugins.execution import execute
from meridian.plugins.manifest import PluginInfo
from meridian.plugins.operations import PluginInstanceStorage, PluginUserOperations
from meridian.plugins.sdk import PluginHost, PluginUserContext
from meridian.plugins.timer import register_timer
from meridian.plugins.worker import WorkerError

log = get_logger(__name__)


async def _scheduled_user(job: JobContext, plugin: LoadedPlugin, user: PluginUserContext) -> None:
    callback = plugin.context.user_sync
    if callback is None:
        return
    for attempt in range(2):
        try:
            async with job.session() as session:
                settings = await user.get_settings(session)
                if settings.get(grant_key(plugin.module)) is not True:
                    return
                state = await PluginUserOperations(user).run_sync(session, job.runtime, callback)
            if not state.error_code:
                return
        except (ConflictError, NotFoundError, PermissionDeniedError):
            return
        except Exception as exc:
            log.warning(
                "meridian.plugins.user_job_failed",
                plugin_id=user.plugin_id,
                user_id=user.user_id,
                error_type=type(exc).__name__,
            )
        if not attempt:
            await asyncio.sleep(0.25)


def _schedule(plugin: LoadedPlugin, item: Declaration, scope: str) -> None:
    info = plugin.info
    descriptor = JobDescriptor(
        name=f"plugin.{info.id}.sync"
        if item.configurable_interval and scope == "user"
        else f"plugin.{info.id}.{scope}",
        schedule_interval_key="interval_seconds"
        if item.configurable_interval and scope == "user"
        else None,
        title=info.name + " · " + scope,
        description="独立插件定时任务",
        default_interval_seconds=item.interval,
        parallel=False,
        max_attempts=2 if scope == "global" else 1,
    )
    JobRegistry().register(descriptor)

    async def run(job: JobContext) -> None:
        if not plugin.context.is_enabled():
            return
        if scope == "global":
            async with job.session() as session:
                await execute(
                    session, job.runtime, info, item, user=None, scope=scope, entry="run_global"
                )
            return
        host = PluginHost(info.id, job.runtime)
        store = PluginInstanceStorage(info.id)
        async with job.session() as session:
            cursor = await store.get(session, "sdk.schedule_cursor")
        resumed = cursor is not None
        while plugin.context.is_enabled() and not await job.should_cancel():
            async with job.session() as session:
                ids = await host.list_enabled_user_ids(session, before_id=cursor)
                if not ids and resumed:
                    # 上轮在最后一个用户处中断，本轮从头开始。
                    ids = await host.list_enabled_user_ids(session)
                resumed = False
                if not ids:
                    if cursor is not None:
                        await store.delete(session, "sdk.schedule_cursor")
                    return
            for uid in ids:
                if await job.should_cancel() or not plugin.context.is_enabled():
                    return
                # 先单独记录本次尝试，避免慢用户反复耗尽批次时间。被打断者在下个完整周期重试。
                async with job.session() as session:
                    await store.set(session, "sdk.schedule_cursor", uid)
                cursor = uid
                await _scheduled_user(job, plugin, host.for_user(uid))

    plugin.context.register_job(descriptor, run)


def _route(ctx: PluginContext, item: Declaration, name: str, description: str) -> None:
    if name in {"sync", "run_global", "run_admin"} or name.startswith("_"):
        raise ValueError("保留的入口名称")
    router = APIRouter()
    ctx.register_api_permission(key=name, title=description, description=description)

    @router.post("/query/" + name, dependencies=[Depends(require_plugin_scope(name))])
    async def query(
        request: Request,
        session: ApiSession,
        principal: ApiPluginPrincipal,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        user = PluginUserContext(plugin_id=ctx.info.id, user_id=principal.user_id)
        try:
            result = await execute(
                session,
                request.state.runtime,
                ctx.info,
                item,
                user=user,
                scope="user",
                entry=name,
                payload=payload,
            )
        except (WorkerError, TimeoutError, OSError, ValueError) as exc:
            raise InvalidPayloadError("插件请求未完成") from exc
        # execute 已持锁复验账号、个人授权和插件。短请求复用当前连接，避免嵌套借用连接池。
        if not await PluginApiTokenService().is_active(
            session,
            token_id=principal.token_id,
            key_version=principal.key_version,
            user_id=principal.user_id,
        ):
            raise PermissionDeniedError("设备授权已失效")
        return result

    ctx.register_router(router)


def _register_provider(ctx: PluginContext, item: Declaration) -> None:
    provider = item.reminder
    if provider is None or provider.transport != "worker":
        return

    async def send(context: ReminderProviderContext) -> None:
        user = PluginUserContext(plugin_id=ctx.info.id, user_id=context.user_id)
        await execute(
            context.session,
            context.runtime,
            ctx.info,
            item,
            user=user,
            scope="user",
            entry="send_reminder",
            reminder=context.message,
        )

    ctx.register_reminder_provider(
        provider.name, title=provider.title, description=provider.description, sender=send
    )
    if provider.priorities:

        def priorities() -> tuple[SettingDescriptor, ...]:
            types = {k: v.name for k, v in registered_reminder_types().items()}
            types.setdefault("plugin_direct", "插件直接发送")
            return tuple(
                SettingDescriptor(
                    key=f"priority_{key}",
                    type=SettingType.INT,
                    default=5,
                    minimum=0,
                    maximum=10,
                    description=f"{provider.title} 优先级：{label}（{key}）",
                )
                for key, label in sorted(types.items())
            )

        ctx.register_user_settings_factory(priorities)


def load_isolated(root: Path) -> LoadedPlugin:
    """读取清单并准备回调，整个装配过程无需在宿主中导入插件。"""
    item = read_declaration(root)
    info = PluginInfo(
        id=root.name, name=item.name, version=item.version, origin="dir", path=root.resolve()
    )
    ctx = PluginContext(info)
    if item.mcp_tools:
        from meridian.mcp.tools.calendars import calendar_projection

        ctx.mcp_revision = grant_key(item)
        for tool in item.mcp_tools:
            ctx.register_mcp_tool(
                tool.name,
                calendar_projection(tuple(tool.output)),
                description="读取本人日历：" + ", ".join(tool.output),
                write=False,
            )
    register_settings(ctx, item)
    validate_visible_when_references(ctx.user_settings, info.id)
    validate_visible_when_references(ctx.admin_settings, info.id)
    _register_provider(ctx, item)
    if item.task_catalog:
        for key, description in CATALOG_PERMISSIONS.items():
            ctx.register_api_permission(key=key, title=description, description=description)
    if item.task_sync:
        ctx.register_api_permission(
            key="tasks.read",
            title="读取设备同步待办",
            description="预览并增量读取本人所选日历中的可同步待办。",
        )
        ctx.register_api_permission(
            key="tasks.write",
            title="提交设备待办变更",
            description="须同时授予待办读取，仅新增、关联和修改单项，不删除。",
        )
    if item.timer_write:
        register_timer(ctx, item)
    if item.device_sync or (item.reminder and item.reminder.transport == "sse"):
        register_devices(ctx, item)
    plugin = LoadedPlugin(info=info, context=ctx, module=item)
    if "user" in item.scopes and item.sync:

        async def sync(
            session: AsyncSession, user: PluginUserContext, runtime: RuntimeSettings
        ) -> dict[str, int]:
            return await execute(
                session, runtime, info, item, user=user, scope="user", entry="sync"
            )

        ctx.register_user_sync(sync)
    for scope in ("user", "global"):
        if scope in item.scopes and item.interval and (scope == "global" or item.sync):
            _schedule(plugin, item, scope)
    for route in item.routes:
        _route(ctx, item, route.name, route.description)
    return plugin
