"""受宿主身份约束的插件进程调用与事务内资源访问。"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.errors import InvalidPayloadError, PermissionDeniedError
from meridian.core.logging import get_logger
from meridian.db.models.resource import DavResource
from meridian.db.models.user import User
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.events.schemas import EventFields
from meridian.domain.plugin_settings.service import PluginSettingsService, lock_plugin_settings
from meridian.domain.reminders.registry import ReminderMessage
from meridian.domain.tasks.schemas import PartialFields, TaskFields
from meridian.plugins.declarations import CATALOG_PERMISSIONS, Declaration, catalog_ids, grant_key
from meridian.plugins.device import project
from meridian.plugins.manifest import PluginInfo
from meridian.plugins.operations import PluginInstanceStorage, PluginUserStorage, plugin_session
from meridian.plugins.sdk import PluginHost, PluginUserContext
from meridian.plugins.snapshot_apply import apply_snapshot
from meridian.plugins.worker import invoke

log = get_logger(__name__)


@dataclass
class _Access:
    settings: dict[str, object]
    connections: dict[str, dict[str, object]]
    calendar: int = 0
    timer_write: bool = False
    timer_state: bool = False
    tasks_read: bool = False
    tasks_write: bool = False
    catalog: frozenset[str] = frozenset()
    projects: tuple[int, ...] = ()
    tags: tuple[int, ...] = ()

    def effective_catalog(self, plugin: str, scopes: frozenset[str]) -> frozenset[str]:
        """同时核实 PAT 和个人开关，关联写不继承对象写入权限。"""
        granted = {k for k in self.catalog if f"{plugin}.{k}" in scopes}
        tasks = self.tasks_write and {plugin + ".tasks.read", plugin + ".tasks.write"} <= scopes
        return frozenset(
            k
            for k in granted
            if k.rsplit(".", 1)[0] + ".read" in granted and (not k.endswith(".assign") or tasks)
        )


async def _access(
    session: AsyncSession,
    info: PluginInfo,
    item: Declaration,
    user: PluginUserContext | None,
    scope: str,
) -> _Access:
    service = PluginSettingsService()
    if scope not in item.scopes or (scope == "user") != (user is not None):
        raise PermissionDeniedError("插件未声明作用域")
    if user is not None:
        if user.plugin_id != info.id or scope != "user":
            raise PermissionDeniedError("插件身份不匹配")
        values = await user.get_settings(session)
        if values.get(grant_key(item)) is not True:
            raise PermissionDeniedError("请先授权插件")
    else:
        values = {}
    admin = {e.key: e.value for e in await service.list_admin(session, info.id)}
    if admin.get("enabled") is not True:
        raise PermissionDeniedError("插件已停用")
    source = values if user else admin
    result = _Access({s.key: source[s.key] for s in item.settings if s.scope == scope}, {})
    if user and (item.device_sync or (item.reminder and item.reminder.priorities)):
        result.settings.update(
            {k: v for k, v in values.items() if k.startswith(("priority_", "sync_item_"))}
        )
    if user and item.timer_write:
        result.timer_write = values.get("sdk_timer_write") is True
        result.timer_state = values.get("sdk_timer_state") is True
    if user and item.task_catalog:
        result.catalog = frozenset(
            k for k in CATALOG_PERMISSIONS if values.get("sdk_" + k.replace(".", "_")) is True
        )
        result.projects = catalog_ids(values["sdk_catalog_projects"])
        result.tags = catalog_ids(values["sdk_catalog_tags"])
    if user and item.task_sync:
        result.tasks_read = values.get("sdk_tasks_read") is True
        result.tasks_write = result.tasks_read and values.get("sdk_tasks_write") is True
    if user and (item.permissions or item.timer_write or item.task_sync) and not item.snapshots:
        target = values["sdk_calendar"]
        if type(target) is not int or target <= 0:
            raise PermissionDeniedError("请选择授权日历")
        result.calendar = target
    for conn in item.connections:
        prefix = f"sdk_{conn.name}_"
        if values.get(prefix + "active") is not True:
            continue
        config = admin if conn.shared else values
        fields = {key: config[prefix + key] for key in ("endpoint", "account", "credential")}
        if not fields["endpoint"]:
            raise InvalidPayloadError("已启用的连接缺少地址")
        result.connections[conn.name] = {"name": conn.name, "shared": conn.shared, **fields}
    return result


def mapping_key(item: Declaration, access: _Access, kind: str, conn: object, remote: object) -> str:
    """沿用 import_task / import_event 的来源范围，不接收客户端映射键。"""
    identity: list[object] = [access.calendar, kind, conn]
    if conn is not None:
        if not isinstance(conn, str) or conn not in access.connections:
            raise PermissionDeniedError("连接未启用")
        connection = access.connections[conn]
        identity.extend([connection["endpoint"], connection["account"], connection["shared"]])
    elif item.connections:
        raise PermissionDeniedError("需要指定有效连接")
    if not isinstance(remote, str) or not remote.strip():
        raise InvalidPayloadError("缺少来源标识")
    identity.append(remote)
    return "mapping." + hashlib.sha256(json.dumps(identity).encode()).hexdigest()


def task_source_key(calendar: int, resource: int, generation: int) -> str:
    """本人插件空间内已确认的待办来源，按具体日历和资源代次隔离。"""
    return f"bridge.v1.source.{calendar}.{resource}.{generation}"


async def timer_access(
    session: AsyncSession, info: PluginInfo, item: Declaration, user: PluginUserContext
) -> _Access:
    """检查本人独立授权。返回值仅供宿主解析已启用的映射来源。"""
    if not item.timer_write:
        raise PermissionDeniedError("未声明设备计时写入")
    access = await _access(session, info, item, user, "user")
    if not access.timer_write:
        raise PermissionDeniedError("请本人开启设备计时写入")
    return access


async def _native(
    session: AsyncSession,
    host: PluginHost,
    user: PluginUserContext,
    access: _Access,
    item: Declaration,
    frame: dict[str, Any],
) -> object:
    op = frame["op"]
    uid = user.user_id
    cal = access.calendar
    if op in ("tasks", "events") and f"{op}.read" in item.permissions:
        start, end = datetime.fromisoformat(frame["start"]), datetime.fromisoformat(frame["end"])
        if (
            not start.tzinfo
            or not end.tzinfo
            or not timedelta(0) < end - start <= timedelta(days=366)
        ):
            raise InvalidPayloadError("时间范围无效")
        tz = await session.scalar(select(User.default_tzid).where(User.id == uid))
        if op == "tasks":
            rows = await host.tasks.list_occurrences(
                session, [cal], start, end, user_id=uid, default_tzid=tz or "UTC"
            )
        else:
            rows = await host.events.list_occurrence_views(
                session, uid, [cal], start, end, default_tzid=tz or "UTC"
            )
        return [asdict(row) for row in rows if not row.overlay_hidden and row.overlay != "hide"]

    kind = {"import_event": "events", "import_task": "tasks"}.get(op)
    if op in ("rename_imported", "delete_imported"):
        kind = frame["kind"]
    action = "delete" if op == "delete_imported" else "write"
    if kind not in ("events", "tasks") or f"{kind}.{action}" not in item.permissions:
        raise PermissionDeniedError("未授权的操作")
    conn = frame.get("connection")
    key = mapping_key(item, access, kind, conn, frame["remote"])
    store = PluginUserStorage(user)
    prior = await store.get(session, key)
    summary = frame.get("summary")
    if not isinstance(summary, str) or not summary.strip():
        if op != "delete_imported":
            raise InvalidPayloadError("缺少标题")
        summary = ""
    service = host.events if kind == "events" else host.tasks
    if op in ("rename_imported", "delete_imported"):
        if prior is None:
            return "missing"
        if prior.get("bridge"):
            return "conflict"
        # 锁住匹配的资源再通过领域层写入，避免用户编辑发生在复验与更新之间。
        current = await session.scalar(
            select(DavResource)
            .where(
                DavResource.id == prior["id"],
                DavResource.collection_id == cal,
                DavResource.deleted_at.is_(None),
            )
            .execution_options(populate_existing=True)
            .with_for_update()
        )
        if not current or (current.generation, current.etag) != (
            prior["generation"],
            prior["etag"],
        ):
            return "conflict"
        if op == "delete_imported":
            await service.delete(session, uid, current.id, as_writable=True)
            await store.delete(session, key)
        else:
            updated = await service.update(
                session, uid, current.id, PartialFields(summary=summary), as_writable=True
            )
            await store.set(session, key, {**prior, "etag": updated.etag})
        return "applied"
    if prior is not None:
        resource = await service.get(session, uid, prior["id"])
        if resource.collection_id != cal or resource.generation != prior["generation"]:
            raise PermissionDeniedError("映射目标已变更")
        return resource.id
    if op == "import_event":
        event = EventFields(
            summary=summary, dtstart=date.fromisoformat(frame["date"]), time_type="date"
        )
        created = await host.events.create(session, uid, cal, event, as_writable=True)
    else:
        task = TaskFields(
            summary=summary, due=date.fromisoformat(frame["date"]) if frame.get("date") else None
        )
        created = await host.tasks.create(session, uid, cal, task, as_writable=True)
    resource = await service.get(session, uid, created.resource_id)
    await store.set(
        session, key, {"id": resource.id, "generation": resource.generation, "etag": created.etag}
    )
    return created.resource_id


async def execute(
    session: AsyncSession,
    runtime: RuntimeSettings,
    info: PluginInfo,
    item: Declaration,
    *,
    user: PluginUserContext | None,
    scope: str,
    entry: str,
    payload: dict[str, Any] | None = None,
    reminder: ReminderMessage | None = None,
    device: tuple[str, str, list[str]] | None = None,
) -> dict[str, Any]:
    """默认与调用共用事务。完整快照逐路提交，授权变化时放弃尚未提交的写入。"""
    access = await _access(session, info, item, user, scope)
    store = PluginUserStorage(user) if user else PluginInstanceStorage(info.id)
    host = PluginHost(info.id, runtime)

    pending: dict[str, list[dict[str, Any]]] = {}
    failed = False

    async def check(db: AsyncSession = session) -> None:
        if access != await _access(db, info, item, user, scope):
            raise PermissionDeniedError("插件配置已改变")

    async def dispatch(frame: dict[str, Any]) -> object:
        await check()
        op = frame["op"]
        if reminder or device:
            raise PermissionDeniedError("此回调只能使用宿主提供的数据")
        if op in ("get", "set", "delete"):
            key = frame["key"]
            if not isinstance(key, str) or not key:
                raise InvalidPayloadError("无效存储键")
            key = scope + "." + key
            if op == "get":
                return await store.get(session, key, frame.get("default"))
            if payload is not None:
                raise PermissionDeniedError("客户端仅可读取")
            if op == "set":
                await store.set(session, key, frame["value"])
            else:
                await store.delete(session, key)
            return None
        if user is None or payload is not None:
            raise PermissionDeniedError("此入口没有原生资源权限")
        if item.snapshots:
            nonlocal failed
            if op == "snapshot_failure":
                stage = frame.get("stream")
                code = frame.get("code")
                if stage not in {"login", *(s.stream for s in item.snapshots)} or code not in {
                    "captcha_required",
                    "identity_changed",
                    "authentication",
                    "timeout",
                    "remote",
                    "invalid_data",
                    "failed",
                }:
                    raise InvalidPayloadError("未声明的故障类别")
                log.warning(
                    "meridian.plugins.source_failed",
                    plugin_id=info.id,
                    stream=stage,
                    error_code=code,
                )
                failed = True
                return None
            spec = next((v for v in item.snapshots if v.stream == frame.get("stream")), None)
            if spec is None or op not in ("snapshot_begin", "snapshot_part", "snapshot_apply"):
                raise PermissionDeniedError("未授权的快照流")
            if op == "snapshot_begin":
                pending[spec.stream] = []
                return None
            if spec.stream not in pending:
                raise InvalidPayloadError("快照流尚未开始")
            rows = pending[spec.stream]
            rows.extend(frame["rows"])
            if len(rows) > 20000:
                raise InvalidPayloadError("快照记录过多")
            if op == "snapshot_part":
                return None
            pending.pop(spec.stream)
            try:
                async with plugin_session(session) as phase:
                    await check(phase)
                    # 领域服务缓存 ORM 对象，回滚后的对象不可复用于下一路。
                    conflicts = await apply_snapshot(
                        phase,
                        PluginHost(info.id, runtime),
                        user,
                        access.settings,
                        spec,
                        frame["source"],
                        rows,
                    )
                    await phase.execute(
                        select(User.id).where(User.id == user.user_id).with_for_update(read=True)
                    )
                    await lock_plugin_settings(phase, info.id, writing=False)
                    await check(phase)
                return conflicts
            except PermissionDeniedError:
                raise
            except Exception as exc:
                failed = True
                log.warning(
                    "meridian.plugins.snapshot_failed",
                    plugin_id=info.id,
                    stream=spec.stream,
                    error_type=type(exc).__name__,
                )
                return None
        return await _native(session, host, user, access, item, frame)

    request: dict[str, Any] = {
        "entry": entry,
        "scope": scope,
        "connections": access.connections,
        "settings": access.settings,
    }
    if payload is not None:
        # 客户端回调只能看插件为本人保存的非敏感数据。
        request.update(payload=payload, connections={}, settings={})
    if device is not None:
        if user is None or not item.device_sync:
            raise PermissionDeniedError("未声明设备能力")
        request.update(
            device=await project(session, runtime, host, user, access.settings, *device),
            settings={},
            connections={},
        )
    if reminder is not None:
        request.update(reminder=asdict(reminder))
    result = await invoke(info.path, request, dispatch, deadline_seconds=item.timeout)
    if failed or pending:
        raise InvalidPayloadError("有快照流未完成")
    if user:
        await session.execute(
            select(User.id).where(User.id == user.user_id).with_for_update(read=True)
        )
    await lock_plugin_settings(session, info.id, writing=False)
    await check()
    return result
