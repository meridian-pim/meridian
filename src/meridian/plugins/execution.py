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
from meridian.db.models.resource import DavResource
from meridian.db.models.user import User
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.events.schemas import EventFields
from meridian.domain.plugin_settings.service import PluginSettingsService, lock_plugin_settings
from meridian.domain.tasks.schemas import PartialFields, TaskFields
from meridian.plugins.declarations import Declaration, grant_key
from meridian.plugins.manifest import PluginInfo
from meridian.plugins.operations import PluginInstanceStorage, PluginUserStorage
from meridian.plugins.sdk import PluginHost, PluginUserContext
from meridian.plugins.worker import invoke


@dataclass
class _Access:
    settings: dict[str, object]
    connections: dict[str, dict[str, object]]
    calendar: int = 0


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
    if user and item.permissions:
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
    identity: list[object] = [cal, kind, conn]
    if conn is not None:
        connection = access.connections[conn]
        identity.extend([connection["endpoint"], connection["account"], connection["shared"]])
    elif item.connections:
        raise PermissionDeniedError("需要指定有效连接")
    remote = frame["remote"]
    if not isinstance(remote, str) or not remote.strip():
        raise InvalidPayloadError("缺少来源标识")
    identity.append(remote)
    key = "mapping." + hashlib.sha256(json.dumps(identity).encode()).hexdigest()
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
) -> dict[str, Any]:
    """使用同一事务执行插件调用，配置或授权中途变化时放弃全部写入。"""
    access = await _access(session, info, item, user, scope)
    store = PluginUserStorage(user) if user else PluginInstanceStorage(info.id)
    host = PluginHost(info.id, runtime)

    async def check() -> None:
        if access != await _access(session, info, item, user, scope):
            raise PermissionDeniedError("插件配置已改变")

    async def dispatch(frame: dict[str, Any]) -> object:
        await check()
        op = frame["op"]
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
    result = await invoke(info.path, request, dispatch, deadline_seconds=item.timeout)
    if user:
        await session.execute(
            select(User.id).where(User.id == user.user_id).with_for_update(read=True)
        )
    await lock_plugin_settings(session, info.id, writing=False)
    await check()
    return result
