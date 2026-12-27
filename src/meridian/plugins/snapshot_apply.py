"""目录插件完整快照的资源归属、短事务与分块基线。"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.errors import PermissionDeniedError
from meridian.domain.events.schemas import EventFields, PartialEventFields
from meridian.domain.tasks.schemas import TaskFields
from meridian.plugins.declarations import Snapshot
from meridian.plugins.operations import PluginUserStorage
from meridian.plugins.sdk import PluginHost, PluginUserContext
from meridian.plugins.snapshot import SnapshotPlan, SnapshotScope, plan_snapshot

_CHUNK_BYTES = 16_000
_MAX_CHUNKS = 10_000


@dataclass
class OwnedState:
    """当前账号已验证的资源身份和本次范围。"""

    source: str
    owners: dict[str, tuple[int, str]]
    scope_ids: set[str]
    old_chunk_count: int
    key: str


async def plan_owned_snapshot(
    session: Any,
    storage: Any,
    *,
    user_id: int,
    plugin_id: str,
    collection_id: int,
    stream: str,
    source: str,
    uid_prefix: str,
    source_ids: list[str],
    existing: list[tuple[str, int, str | None]],
) -> tuple[SnapshotPlan, OwnedState, int]:
    """只更新或删除资源 ID 与本人基线一致的记录，跳过未知碰撞。"""
    account = source.split(":", 1)[0]
    if not account or not account.isalnum() or len(account) > 64:
        raise ValueError("快照账号范围无效")
    key = f"snapshot2.{stream}.{collection_id}.{account}"
    manifest = await storage.get(session, key)
    owners: dict[str, tuple[int, str]] = {}
    previous_scope: set[str] = set()
    previous_source = ""
    count = 0
    if manifest is not None:
        if (
            not isinstance(manifest, dict)
            or not isinstance(manifest.get("source"), str)
            or isinstance(manifest.get("chunks"), bool)
            or not isinstance(manifest.get("chunks"), int)
            or not 0 <= manifest["chunks"] <= _MAX_CHUNKS
        ):
            raise ValueError("快照归属基线无效")
        previous_source = manifest["source"]
        count = manifest["chunks"]
        for index in range(count):
            chunk = await storage.get(session, f"{key}.{index}")
            if not isinstance(chunk, list):
                raise TypeError("快照归属分块无效")
            for row in chunk:
                if not isinstance(row, list) or len(row) not in (3, 4):
                    raise ValueError("快照归属分块无效")
                if (
                    not isinstance(row[0], str)
                    or not row[0].startswith(uid_prefix)
                    or row[0] == uid_prefix
                    or isinstance(row[1], bool)
                    or not isinstance(row[1], int)
                    or row[1] <= 0
                    or row[0] in owners
                ):
                    raise ValueError("快照归属分块无效")
                # 旧版只有 UID 和资源 ID，无法证明资源生命周期，不能认领。
                if len(row) == 3:
                    if not isinstance(row[2], bool):
                        raise ValueError("快照归属分块无效")
                    continue
                if not isinstance(row[2], str) or not row[2] or not isinstance(row[3], bool):
                    raise ValueError("快照归属分块无效")
                owners[row[0]] = (row[1], row[2])
                if row[3]:
                    previous_scope.add(row[0])
    scope = SnapshotScope(
        plugin_id=plugin_id,
        user_id=user_id,
        collection_id=collection_id,
        stream=stream,
        source=source,
    )
    existing_ids = [uid for uid, _, _ in existing]
    # 先对原始序列校验重复和命名空间，不能让字典折叠异常。
    plan_snapshot(
        source_ids,
        existing_ids,
        source_scope=scope,
        existing_scope=scope,
        uid_prefix=uid_prefix,
        mode="incremental",
        complete=True,
    )
    actual = {uid: (resource_id, revision) for uid, resource_id, revision in existing}
    owned = {uid: owner for uid, owner in owners.items() if actual.get(uid) == owner}
    conflicts = {uid for uid in source_ids if uid in actual and uid not in owned}
    conflicts.update(uid for uid in previous_scope if uid in actual and uid not in owned)
    safe_source = [uid for uid in source_ids if uid not in conflicts]
    writes = plan_snapshot(
        safe_source,
        existing_ids,
        source_scope=scope,
        existing_scope=scope,
        uid_prefix=uid_prefix,
        mode="incremental",
        complete=True,
    )
    eligible = [uid for uid in previous_scope if uid in owned] if previous_source == source else []
    if not source_ids and not eligible:
        deletes: tuple[str, ...] = ()
    else:
        deletes = plan_snapshot(
            source_ids,
            eligible,
            source_scope=scope,
            existing_scope=scope,
            uid_prefix=uid_prefix,
            mode="full",
            complete=True,
        ).delete
    for uid in deletes:
        owned.pop(uid, None)
    state = OwnedState(
        source=source,
        owners=owned,
        scope_ids=set(safe_source),
        old_chunk_count=count,
        key=key,
    )
    return (
        SnapshotPlan(create=writes.create, update=writes.update, delete=deletes),
        state,
        len(conflicts),
    )


async def save_owned_snapshot(session: Any, storage: Any, *, state: OwnedState) -> None:
    """在业务事务中保存分块基线并清理旧块。"""
    rows = [
        [uid, resource_id, revision, uid in state.scope_ids]
        for uid, (resource_id, revision) in sorted(state.owners.items())
    ]
    chunks: list[list[list[object]]] = []
    chunk: list[list[object]] = []
    size = 2
    for row in rows:
        row_size = len(json.dumps(row, ensure_ascii=False).encode("utf-8")) + 2
        if row_size > _CHUNK_BYTES - 2:
            raise ValueError("快照单项过大")
        if size + row_size > _CHUNK_BYTES:
            chunks.append(chunk)
            chunk = []
            size = 2
        chunk.append(row)
        size += row_size
    if chunk:
        chunks.append(chunk)
    if len(chunks) > _MAX_CHUNKS:
        raise ValueError("快照分块过多")
    for index, block in enumerate(chunks):
        await storage.set(session, f"{state.key}.{index}", block)
    await storage.set(session, state.key, {"source": state.source, "chunks": len(chunks)})
    for index in range(len(chunks), state.old_chunk_count):
        await storage.delete(session, f"{state.key}.{index}")


async def refresh_written_versions(
    host: Any,
    session: Any,
    user_id: int,
    collection_id: int,
    state: OwnedState,
    written: dict[str, int],
) -> None:
    """批量确认写入后的资源版本，并与业务写入一起提交。"""
    if not written:
        return
    resources = await host.resources.list_live_in_collection_for_snapshot(
        session, user_id, collection_id
    )
    by_uid = {resource.uid: resource for resource in resources if resource.uid in written}
    if len(by_uid) != len(written):
        raise ValueError("同步写入后的资源无法确认")
    for uid, resource_id in written.items():
        resource = by_uid[uid]
        if (
            resource.id != resource_id
            or not isinstance(resource.revision, str)
            or not resource.revision
        ):
            raise ValueError("同步写入后的资源版本无法确认")
        state.owners[uid] = (resource_id, resource.revision)


async def _target(
    host: PluginHost, session: AsyncSession, user_id: int, settings: dict[str, object], stream: str
) -> int:
    key = "calendar_" + stream
    if settings["writable_calendars"] is True:
        target = settings[key]
        if type(target) is not int or target <= 0:
            raise PermissionDeniedError("未选择目标日历")
        row = await host.collections.get(session, user_id, target)
        host.collections.require_writable(row)
        if row.type != "calendar":
            raise PermissionDeniedError("目标必须是日历")
        return target
    name = settings[key + "_name"]
    if not isinstance(name, str) or not name.strip():
        raise PermissionDeniedError("没有指定只读日历")
    # 旧插件可能按名称选中了本地日历。不可将只读授权解释为写入该日历，
    # 也不能静默另建同名日历而丢失旧基线。仅复用唯一的插件只读日历。
    matches = [
        row
        for row in await host.collections.list_owned(session, user_id)
        if row.type == "calendar" and row.name == name.strip()
    ]
    if matches:
        if len(matches) != 1 or matches[0].source_type != "generated":
            raise ValueError("日历名称冲突，请显式选择原可写日历或更换只读名称")
        return matches[0].id
    return (
        await host.collections.create(
            session, user_id, name=name.strip(), kind="calendar", writable=False
        )
    ).id


def _fields(kind: str, data: dict[str, Any]) -> dict[str, Any]:
    fields = data.copy()
    if kind == "events":
        allowed = {
            "summary",
            "dtstart",
            "dtend",
            "time_type",
            "tzid",
            "description",
            "location",
            "categories",
        }
        if fields.get("time_type") not in ("date", "zoned"):
            raise ValueError("事件时间类型无效")
        for key in ("dtstart", "dtend"):
            fields[key] = (date if fields["time_type"] == "date" else datetime).fromisoformat(
                fields[key]
            )
    else:
        allowed = {
            "summary",
            "due",
            "time_type",
            "tzid",
            "description",
            "status",
            "percent_complete",
            "completed",
        }
        for key in ("due", "completed"):
            if fields.get(key) is not None:
                fields[key] = datetime.fromisoformat(fields[key])
        for key in ("time_type", "tzid"):
            if fields.get(key) is None:
                fields.pop(key, None)
    if not fields.keys() <= allowed:
        raise ValueError("未知快照字段")
    return fields


async def apply_snapshot(
    session: AsyncSession,
    host: PluginHost,
    user: PluginUserContext,
    settings: dict[str, object],
    spec: Snapshot,
    source: str,
    rows: list[dict[str, Any]],
) -> int:
    """保留旧 snapshot2 基线。来源、UID 和版本均在宿主核验，插件不能指定本地资源编号。"""
    uid = user.user_id
    cal = await _target(host, session, uid, settings, spec.stream)
    store = PluginUserStorage(user)
    resources = await host.resources.list_live_in_collection_for_snapshot(session, uid, cal)
    existing: list[tuple[str, int, str | None]] = [
        (r.uid, r.id, r.revision) for r in resources if r.uid and r.uid.startswith(spec.prefix)
    ]
    plan, state, conflicts = await plan_owned_snapshot(
        session,
        store,
        plugin_id=user.plugin_id,
        user_id=uid,
        collection_id=cal,
        stream=spec.stream,
        source=source,
        uid_prefix=spec.prefix,
        source_ids=[row["uid"] for row in rows],
        existing=existing,
    )
    mapped = {row["uid"]: row["fields"] for row in rows}
    ids = {key: rid for key, rid, _ in existing}
    service = host.events if spec.kind == "events" else host.tasks
    written: dict[str, int] = {}
    writable = settings["writable_calendars"] is True
    for key in plan.create:
        fields = _fields(spec.kind, mapped[key])
        if spec.kind == "events":
            result = await host.events.create(
                session, uid, cal, EventFields(**fields), as_writable=writable, uid=key
            )
        else:
            result = await host.tasks.create(
                session, uid, cal, TaskFields(**fields), as_writable=writable, uid=key
            )
        written[key] = result.resource_id
    for key in plan.update:
        await service.update(
            session,
            uid,
            ids[key],
            PartialEventFields(**_fields(spec.kind, mapped[key])),
            as_writable=writable,
        )
        written[key] = ids[key]
    for key in plan.delete:
        await service.delete(session, uid, ids[key], as_writable=writable)
    await refresh_written_versions(host, session, uid, cal, state, written)
    await save_owned_snapshot(session, store, state=state)
    return conflicts
