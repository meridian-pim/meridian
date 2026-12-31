"""单来源待办交换。设备只提交三项业务字段，不接收 DAV 文本或宿主路径。"""

import hmac
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from hashlib import sha256
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.api.schemas.plugins import (
    CatalogIntent,
    CatalogRead,
    CatalogScan,
    CatalogSubmission,
    TaskBase,
    TaskDecision,
    TaskExchange,
    TaskScan,
    TaskSubmission,
    TaskValues,
)
from meridian.api.v1.typed_resources import lock_owned_resource
from meridian.core.clock import get_clock
from meridian.core.errors import (
    ConflictError,
    InvalidPayloadError,
    NotFoundError,
    PermissionDeniedError,
)
from meridian.db.models.collection import DavCollection
from meridian.db.models.plugin_api_token import PluginApiToken
from meridian.db.models.plugin_storage import UserPluginStorage
from meridian.db.models.resource import DavResource
from meridian.db.models.tag import ResourceTag, Tag
from meridian.db.models.task_organization import TaskLink
from meridian.db.models.user import User
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.plugin_api_tokens.service import PluginApiTokenService, VerifiedPluginApiToken
from meridian.domain.plugin_settings.service import lock_plugin_settings
from meridian.domain.plugin_settings.storage import PluginStorageService
from meridian.domain.resources.schemas import WriteMeta
from meridian.domain.tasks.schemas import PartialTaskFields, TaskFields
from meridian.domain.tasks.write import TaskWriteService
from meridian.formats.ical.from_fields import extract_hashtags
from meridian.formats.ical.structure import find_main_components, parse_tree
from meridian.plugins.declarations import Declaration
from meridian.plugins.execution import _access, mapping_key, task_source_key
from meridian.plugins.loader import get_loaded_plugins
from meridian.plugins.sdk import PluginUserContext


def _encode(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def _hash(value: object) -> str:
    return sha256(_encode(value)).hexdigest()


def task_scope(plugin: str, uid: int, device: int, calendar: int) -> str:
    """以稳定签发记录绑定队列，不使用密钥、标签、到期时间或本次轮换时间。"""
    return _hash(["tasks.v1", plugin, uid, device, calendar])


def catalog_scope(plugin: str, uid: int, device: int, calendar: int) -> str:
    """可选扩展来源，不改动旧队列或把勾选目录明文装入游标。"""
    return _hash(["catalog.v1", plugin, uid, device, calendar])


def _wire(cmd: TaskExchange) -> dict[str, Any]:
    # 省略新增可选项时必须逐字兼容旧确认和操作回执的摘要。
    data = cmd.model_dump()
    if not cmd.catalog_scope:
        data.pop("catalog_scope")
    return data


# 先按权限过滤再分页。不在范围内与删除统一为不可用，不能推断为删除。
_VISIBLE = """
SELECT r.id FROM dav_resources r
JOIN calendar_index i ON i.resource_id=r.id AND i.collection_id=r.collection_id
LEFT JOIN task_links l ON l.resource_id=r.id
WHERE r.collection_id=:cal AND r.deleted_at IS NULL AND r.component_type='VTODO'
AND r.source_type='local' AND r.external_source_id IS NULL
AND r.generated_kind IS NULL AND r.generated_from_id IS NULL
AND (l.project_id IS NULL OR l.project_id=ANY(CAST(:projects AS bigint[])))
AND (NOT :expanded OR NOT EXISTS(SELECT FROM task_links child WHERE child.parent_id=r.id))
AND l.parent_id IS NULL AND (l.user_id IS NULL OR l.user_id=:uid)
AND NOT i.is_recurring AND upper(coalesce(i.status,'')) IN ('','NEEDS-ACTION','IN-PROCESS','COMPLETED')
AND NOT EXISTS (SELECT 1 FROM calendar_overlays o WHERE o.user_id=:uid AND o.collection_id=:cal AND o.uid=r.uid)
"""
_ONE = text(_VISIBLE + " AND r.id=:rid")
_SCAN = text(_VISIBLE + " AND r.id>:after ORDER BY r.id LIMIT :size")


@dataclass
class Exchange:
    """请求级已授权来源。调用方负责将变更、映射和回执一起提交。"""

    db: AsyncSession
    plugin: str
    uid: int
    device: int
    cal: int
    secret: bytes
    writable: bool
    catalog: frozenset[str] = frozenset()
    projects: tuple[int, ...] = ()
    tags: tuple[int, ...] = ()

    def _visibility(self) -> dict[str, Any]:
        return {
            "uid": self.uid,
            "cal": self.cal,
            "projects": list(self.projects),
            "expanded": bool(self.catalog),
        }

    @property
    def scope(self) -> str:
        """当前账号、日历和签发记录的绑定。"""
        return task_scope(self.plugin, self.uid, self.device, self.cal)

    def _sign(self, *parts: object) -> str:
        return hmac.digest(
            self.secret, _encode(["task-bridge.v1", self.scope, *parts]), "sha256"
        ).hex()

    async def _get(self, key: str) -> Any:
        return await PluginStorageService(self.plugin).get_user(self.db, self.uid, key)

    async def _put(self, key: str, value: object) -> None:
        await PluginStorageService(self.plugin).set_user(self.db, self.uid, key, value)

    async def check(self) -> None:
        """响应前复核令牌，失效则回滚本次事务。"""
        if not await PluginApiTokenService().is_active(
            self.db, token_id=self.device, user_id=self.uid
        ):
            raise PermissionDeniedError("设备授权失效")

    async def _resource(self, rid: int, *, lock: bool = False) -> DavResource | None:
        params = {"rid": rid, **self._visibility()}
        if rid >= 2**63:
            return None
        # 在同一语句快照内读取内容与归属，避免先检查 ID 再读到已改挂的任务。
        resource = await self.db.scalar(
            select(DavResource)
            .where(DavResource.id.in_(_ONE))
            .execution_options(populate_existing=True),
            params,
        )
        if not resource:
            return None
        if lock:
            resource = await lock_owned_resource(self.db, self.uid, resource)
            if not await self.db.scalar(_ONE, params):
                return None
        return resource

    def _base(self, r: DavResource) -> TaskBase | None:
        try:
            main = find_main_components(parse_tree(r.raw_data, require_single_root=True))
            if len(main) != 1 or main[0].name != "VTODO":
                return None
            comp = main[0]
            if any(
                comp.get(k)
                for k in ("RECURRENCE-ID", "RRULE", "EXDATE", "RDATE", "EXRULE", "RELATED-TO")
            ):
                return None
            if any(
                len(comp.get_all(k)) > 1 or any(p.params for p in comp.get_all(k))
                for k in ("SUMMARY", "DESCRIPTION", "STATUS", "PERCENT-COMPLETE", "COMPLETED")
            ):
                return None
            status = (comp.text("STATUS") or "").upper()
            percent = comp.text("PERCENT-COMPLETE")
            completed = comp.text("COMPLETED")
            done = status == "COMPLETED" or percent == "100"
            if (completed and not done) or (status == "COMPLETED" and percent not in (None, "100")):
                return None
            values = TaskValues(
                title=comp.text("SUMMARY") or "",
                description=comp.text("DESCRIPTION") or "",
                done=done,
            )
        except (ValidationError, InvalidPayloadError):
            return None
        state = _hash([status, percent, completed])
        return TaskBase(
            id=str(r.id), values=values, state=state, version=self._version(r, values, state)
        )

    def _version(self, r: DavResource, values: TaskValues, state: str) -> str:
        return self._sign(
            "catalog-base" if self.catalog else "base",
            r.id,
            r.generation,
            r.uid,
            values.model_dump(),
            state,
        )

    async def _mapping(self, remote: str) -> str:
        item = get_loaded_plugins().plugins[self.plugin].module
        user = PluginUserContext(plugin_id=self.plugin, user_id=self.uid)
        access = await _access(
            self.db, get_loaded_plugins().plugins[self.plugin].info, item, user, "user"
        )
        return mapping_key(item, access, "tasks", None, remote)

    async def _links(self, r: DavResource) -> list[str]:
        table = UserPluginStorage
        return list(
            await self.db.scalars(
                select(table.key)
                .where(
                    table.user_id == self.uid,
                    table.plugin_id == self.plugin,
                    table.key.startswith("mapping."),
                    table.value["id"].astext == str(r.id),
                    table.value["generation"].astext == str(r.generation),
                )
                .limit(2)
            )
        )

    def _source_key(self, r: DavResource) -> str:
        return task_source_key(self.cal, r.id, r.generation)

    def _binding(self, key: str) -> str:
        return "bridge.v1.binding." + _hash([self.scope, key])

    def require_catalog(self, cmd: CatalogIntent | CatalogRead) -> None:
        """对象维护与单条关联分别授权。只有读取权限不能确认绑定。"""
        prefix = f"catalog.{cmd.kind}."
        verb = (
            "read"
            if isinstance(cmd, CatalogRead)
            else ("assign" if cmd.action in ("assign", "unassign") else "write")
        )
        if prefix + verb not in self.catalog:
            raise PermissionDeniedError("未授予该项设备权限")
        if isinstance(cmd, CatalogIntent) and cmd.base:
            allowed = self.projects if cmd.kind == "projects" else self.tags
            if int(cmd.base.id) not in allowed:
                raise PermissionDeniedError("超出授权范围")

    async def associations(self, r: DavResource, base: TaskBase) -> dict[str, Any]:
        """只签入可见关联，隐藏标签不参与投影、计数或版本。"""
        link = await self.db.scalar(
            select(TaskLink)
            .where(TaskLink.resource_id == r.id, TaskLink.user_id == self.uid)
            .execution_options(populate_existing=True)
        )
        values: dict[str, Any] = {}
        if "catalog.projects.read" in self.catalog:
            if link and link.project_id and link.project_id not in self.projects:
                raise PermissionDeniedError("范围已变化")
            values["project_id"] = str(link.project_id) if link and link.project_id else None
        if "catalog.tags.read" in self.catalog:
            ids = await self.db.scalars(
                select(Tag.id)
                .join(ResourceTag, Tag.id == ResourceTag.tag_id)
                .where(
                    ResourceTag.resource_id == r.id, Tag.user_id == self.uid, Tag.id.in_(self.tags)
                )
                .order_by(Tag.id)
            )
            values["tag_ids"] = [str(k) for k in ids]
        values["version"] = self._sign(
            "links", base.version, link.project_version if link else 0, values
        )
        return values

    async def _row(self, r: DavResource, base: TaskBase) -> dict[str, Any]:
        source = await self._get(self._source_key(r)) or {}
        links = await self._links(r)
        linked = links == [source.get("key")]
        if linked and self.catalog:
            linked = await self._get(self._binding(links[0])) == [r.id, r.generation]
        return {
            "base": base.model_dump(),
            **({"links": await self.associations(r, base)} if self.catalog else {}),
            "remote": source.get("remote") if linked else None,
            "needs_lookup": bool(links) and not linked,
            "origin_op_id": source.get("op")
            if linked and source.get("device") == self.device and source.get("etag") == r.etag
            else None,
        }

    async def scan(self, body: TaskScan) -> dict[str, Any]:
        """首页零写预览；只有携带上页游标才确认已送达的版本。每轮以资源 ID 扫描。"""
        if body.scope != self.scope:
            raise PermissionDeniedError("设备或来源已变化")

        async def load(after: int) -> list[int]:
            return list(
                await self.db.scalars(
                    _SCAN, {**self._visibility(), "after": after, "size": body.limit + 1}
                )
            )

        async def project(rid: int) -> dict[str, Any] | None:
            r = await self._resource(rid)
            if not r or not (base := self._base(r)):
                return None
            return await self._row(r, base)

        return await self.page(body, "expanded" if self.catalog else "", load, project)

    async def page(
        self,
        body: TaskScan | CatalogScan,
        stream: str,
        load: Callable[[int], Awaitable[list[int]]],
        project: Callable[[int], Awaitable[dict[str, Any] | None]],
    ) -> dict[str, Any]:
        """各流独立确认，访问范围由调用者先过滤再做键集分页。"""
        scope = self._sign("stream", stream) if stream else self.scope
        key = "bridge.v1.cursor." + scope
        seen = "bridge.v1.seen." + scope + "."
        state = await self._get(key) or {}
        start = self._sign("start", stream) if stream else self._sign("start")
        after = 0
        if body.cursor:
            if body.cursor == state.get("next"):
                for rid, digest in state["sent"].items():
                    await self._put(seen + rid, digest)
                after = state["after"]
            elif body.cursor == state.get("input"):
                after = state["before"]
            elif body.cursor != start:
                raise ConflictError("游标过期，请重新预览")
        ids = await load(after)
        rows = []
        sent = {}
        skipped = 0
        for rid in ids[: body.limit]:
            row = await project(rid)
            if row is None:
                skipped += 1
                continue
            digest = _hash(row)
            if body.cursor and await self._get(seen + str(rid)) == digest:
                continue
            sent[str(rid)] = digest
            rows.append(row)
        more = len(ids) > body.limit
        cursor = start
        if body.cursor:
            cursor = self._sign("page", body.cursor, after, ids, sent)
            await self._put(
                key,
                {
                    "input": body.cursor,
                    "next": cursor,
                    "sent": sent,
                    "before": after,
                    "after": ids[body.limit - 1] if more else 0,
                },
            )
        return {
            "preview": not body.cursor,
            "items": rows,
            "skipped": skipped,
            "has_more": more,
            "next_cursor": cursor,
        }

    async def preview(self, cmd: TaskExchange) -> dict[str, Any]:
        """预览单项新增或核对映射，不按标题配对。"""
        if cmd.scope != self.scope or not cmd.remote.strip():
            raise PermissionDeniedError("请核对来源")
        key = await self._mapping(cmd.remote)
        prior = await self._get(key)
        if prior:
            r = await self._resource(prior["id"])
            if not r or prior["generation"] != r.generation or not (base := self._base(r)):
                return {"plan": "unavailable"}
            if cmd.action != "bind" or cmd.base != base:
                return {"plan": "mapped", "base": base.model_dump()}
        if cmd.action == "bind" and cmd.base and not cmd.values:
            r = await self._resource(int(cmd.base.id), lock=True)
            if (
                not r
                or self._base(r) != cmd.base
                or await self._links(r) != ([key] if prior else [])
            ):
                return {"plan": "unavailable"}
        elif cmd.action == "create" and cmd.values and not cmd.base and not prior:
            _validate_title(cmd.values.title)
        else:
            raise InvalidPayloadError("请预览新增或绑定单个待办")
        intent = TaskExchange.model_validate(cmd.model_dump(include=set(TaskExchange.model_fields)))
        return {"plan": cmd.action, "confirmation": self._sign("confirm", _wire(intent))}

    async def _write(
        self, runtime: RuntimeSettings, r: DavResource | None, values: TaskValues, changed: set[str]
    ) -> DavResource:
        if "title" in changed:
            _validate_title(values.title)
        writer = TaskWriteService(runtime)
        meta = WriteMeta(actor_id=self.uid, overlay_writes=False)
        fields: dict[str, Any] = {}
        if "done" in changed:
            fields.update(
                status="COMPLETED" if values.done else "NEEDS-ACTION",
                percent_complete=100 if values.done else 0,
                completed=get_clock().now() if values.done else None,
            )
        if not r:
            result = await writer.create(
                self.db,
                self.uid,
                self.cal,
                TaskFields(summary=values.title, description=values.description or None, **fields),
                meta,
            )
            rid = result.resource_id
        else:
            if "title" in changed:
                fields["summary"] = values.title
            if "description" in changed:
                fields["description"] = values.description or None
            if fields:
                await writer.update(
                    self.db,
                    self.uid,
                    r.id,
                    PartialTaskFields(**fields),
                    replace(meta, if_match=r.etag),
                )
            rid = r.id
        await self.db.flush()
        fresh = await self._resource(rid)
        if (
            not fresh
            or not (stored := self._base(fresh))
            or not changed.issubset(_same(stored.values, values))
        ):
            raise ConflictError("原生待办无法保真写入")
        return fresh

    async def _link(self, r: DavResource, key: str, cmd: TaskSubmission) -> None:
        prior = await self._get(key)
        # 旧导入的 ETag 只可由旧写入路径维护，避免重新开启覆盖原生编辑的权限。
        if not prior:
            await self._put(
                key, {"id": r.id, "generation": r.generation, "etag": r.etag, "bridge": True}
            )
        elif prior.get("bridge"):
            await self._put(key, {**prior, "etag": r.etag})
        if cmd.action in ("create", "bind"):
            await self._put(self._binding(key), [r.id, r.generation])
        await self._put(
            self._source_key(r),
            {
                "remote": cmd.remote,
                "key": key,
                "device": self.device,
                "op": cmd.op_id,
                "etag": r.etag,
            },
        )

    async def submit(self, cmd: TaskSubmission, runtime: RuntimeSettings) -> dict[str, Any]:
        """一个操作一笔事务。旧回执不重写资源，不返回已失权内容。"""
        if cmd.scope != self.scope or not self.writable:
            raise PermissionDeniedError("来源或写入授权已变化")
        op = _hash([self.device, cmd.op_id])
        receipt = "bridge.v1.receipt." + op
        digest = _hash(_wire(cmd))
        prior = await self._get(receipt)
        if prior:
            if prior["hash"] != digest:
                raise ConflictError("操作号已用于不同意图")
            acknowledged = {**prior["ack"], "duplicate": True}
            if "id" in acknowledged:
                visible = await self._resource(int(acknowledged["id"]))
                if not visible or not self._base(visible):
                    acknowledged.pop("id")
                    acknowledged.pop("version")
            return acknowledged
        key = await self._mapping(cmd.remote)
        mapping = await self._get(key)
        reason = None
        r = None
        if cmd.action in ("create", "bind"):
            plan = await self.preview(cmd)
            if not cmd.confirmation or plan.get("confirmation") != cmd.confirmation:
                raise ConflictError("预览已变化，请重新核对")
            if cmd.action == "create" and cmd.values:
                r = await self._write(runtime, None, cmd.values, {"title", "description", "done"})
            elif cmd.base:
                r = await self._resource(int(cmd.base.id), lock=True)
            if not r:
                raise ConflictError("待办不可用")
            await self._link(r, key, cmd)
        else:
            if not cmd.base or not mapping or str(mapping["id"]) != cmd.base.id:
                raise ConflictError("需要先核对稳定映射")
            if await self._get(self._binding(key)) != [mapping["id"], mapping["generation"]]:
                raise ConflictError("当前设备须先预览并确认关联")
            if (cmd.action == "edit") != bool(cmd.values):
                raise InvalidPayloadError("请提供编辑后的完整字段")
            r = await self._resource(mapping["id"], lock=True)
            current = self._base(r) if r and r.generation == mapping["generation"] else None
            if not current or not r:
                reason = "unavailable"
            elif cmd.base.version != self._version(r, cmd.base.values, cmd.base.state):
                raise ConflictError("无法核实待办版本")
            elif await self._links(r) != [key]:
                reason = "mapping"
            elif not cmd.values:
                reason = "delete"
            else:
                changed = _changed(cmd)
                collision = any(
                    getattr(current.values, k)
                    not in (getattr(cmd.base.values, k), getattr(cmd.values, k))
                    for k in changed
                )
                if (
                    "done" in changed
                    and current.state != cmd.base.state
                    and current.values.done != cmd.values.done
                ):
                    collision = True
                if collision:
                    reason = "concurrent"
                else:
                    r = await self._write(
                        runtime, r, cmd.values, changed - _same(current.values, cmd.values)
                    )
                    await self._link(r, key, cmd)
        ack: dict[str, Any] = {"op_id": cmd.op_id, "status": "conflict" if reason else "committed"}
        if reason:
            ack["reason"] = reason
            await self._put(
                "bridge.v1.pending." + op,
                {"cmd": cmd.model_dump(), "device": self.device, "cal": self.cal, "reason": reason},
            )
        elif r and (version := self._base(r)):
            ack.update(id=str(r.id), version=version.version)
        await self._put(receipt, {"hash": digest, "ack": ack})
        return {**ack, "duplicate": False}


def _validate_title(title: str) -> None:
    # 原生写入口会把尾随井号词转为标签。未授权的转换必须阻断。
    if not title.strip() or extract_hashtags(title) != (title, []):
        raise InvalidPayloadError("标题会触发原生清理或标签转换，请先核对")


def _same(a: TaskValues, b: TaskValues) -> set[str]:
    return {k for k in TaskValues.model_fields if getattr(a, k) == getattr(b, k)}


def _changed(cmd: TaskSubmission) -> set[str]:
    if not cmd.base or not cmd.values:
        return set()
    return set(TaskValues.model_fields) - _same(cmd.base.values, cmd.values)


async def exchange(
    db: AsyncSession,
    plugin: str,
    token: VerifiedPluginApiToken,
    secret: str,
    *,
    write: bool,
    expanded: str | None = None,
    objects: bool = False,
) -> Exchange:
    """与旧版导入共用用户插件锁及同一映射命名空间，避免两条路径并发创建。"""
    loaded = get_loaded_plugins().get(plugin)
    if not loaded or not isinstance(loaded.module, Declaration) or not loaded.module.task_sync:
        raise NotFoundError("设备待办不可用")
    uid = token.user_id
    await db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:name,0))"),
        {"name": f"meridian.plugin_sync.{plugin}.{uid}"},
    )
    await lock_plugin_settings(db, plugin, writing=False)
    user = PluginUserContext(plugin_id=plugin, user_id=uid)
    access = await _access(db, loaded.info, loaded.module, user, "user")
    catalog = frozenset[str]()
    if expanded is not None:
        catalog = access.effective_catalog(plugin, token.scopes)
        if not catalog or expanded != catalog_scope(plugin, uid, token.token_id, access.calendar):
            raise PermissionDeniedError("设备或目录授权已变化")
    if objects and not catalog:
        raise PermissionDeniedError("未授权项目或标签")
    if not objects and (not access.tasks_read or f"{plugin}.tasks.read" not in token.scopes):
        raise PermissionDeniedError("设备待办未授权")
    writable = access.tasks_write and f"{plugin}.tasks.write" in token.scopes
    if write and not writable and not objects:
        raise PermissionDeniedError("设备待办写入未授权")
    cal = await db.scalar(
        select(DavCollection)
        .where(
            DavCollection.id == access.calendar,
            DavCollection.user_id == uid,
            DavCollection.type == "calendar",
            DavCollection.source_type == "local",
            DavCollection.deleted_at.is_(None),
        )
        .with_for_update(read=not write)
    )
    if not cal or "VTODO" not in cal.supported_components:
        raise PermissionDeniedError("设备来源不可用")
    return Exchange(
        db,
        plugin,
        uid,
        token.token_id,
        cal.id,
        secret.encode(),
        writable,
        catalog,
        access.projects if "catalog.projects.read" in catalog else (),
        access.tags if "catalog.tags.read" in catalog else (),
    )


_PENDING = "bridge.v1.pending."


def _review_proof(
    secret: str, plugin: str, uid: int, key: str, data: Any, *, can_apply: bool
) -> str:
    return hmac.digest(
        secret.encode(), _encode(["catalog-review", plugin, uid, key, data, can_apply]), "sha256"
    ).hex()


async def _catalog_review(
    db: AsyncSession,
    uid: int,
    plugin: str,
    secret: str,
    key: str,
    data: Any,
    *,
    runtime: RuntimeSettings | None = None,
) -> dict[str, Any]:
    from meridian.plugins.task_catalog import approve_name

    cmd = CatalogSubmission.model_validate(data["catalog"])
    device = int(data["device"])
    row: dict[str, Any] = {
        "conflict_id": key[len(_PENDING) :],
        "device": str(device),
        "reason": "catalog_changed",
        "expected": _review_proof(secret, plugin, uid, key, data, can_apply=False),
        "can_apply": False,
        "kind": cmd.kind,
        "action": cmd.action,
        "op_id": cmd.op_id,
        "remote": None,
        "current": None,
        "incoming": None,
    }
    if cmd.action not in ("create", "rename"):
        return row
    stmt = select(PluginApiToken).where(PluginApiToken.id == device, PluginApiToken.user_id == uid)
    token = await db.scalar(stmt.with_for_update(read=True) if runtime else stmt)
    if not token:
        return row
    verified = VerifiedPluginApiToken(device, uid, "", frozenset(token.scopes))
    try:
        ctx = await exchange(
            db,
            plugin,
            verified,
            secret,
            write=runtime is not None,
            expanded=cmd.scope,
            objects=True,
        )
        ctx.require_catalog(cmd)
        await ctx.check()
    except (NotFoundError, PermissionDeniedError):
        return row
    if await approve_name(ctx, cmd, runtime):
        row.update(
            expected=_review_proof(secret, plugin, uid, key, data, can_apply=True),
            reason="catalog_review",
            can_apply=True,
            previous=cmd.base.name if cmd.base else None,
            proposed=cmd.name,
            remote=cmd.remote,
        )
    await ctx.check()
    return row


async def _catalog_decision(
    db: AsyncSession,
    uid: int,
    plugin: str,
    secret: str,
    key: str,
    body: TaskDecision,
    runtime: RuntimeSettings,
) -> None:
    # 先锁本人账号，与目录写、撤权及其他网页裁决串行。放弃只清理本人请求。
    await db.execute(select(User.id).where(User.id == uid).with_for_update(key_share=True))
    store = PluginStorageService(plugin)
    data = await store.get_user(db, uid, key)
    if not data or "catalog" not in data:
        raise ConflictError("请求已变化")
    # 只可放弃的视图即使以后恢复授权也不能转用作审批。
    approved_view = _review_proof(secret, plugin, uid, key, data, can_apply=True)
    if body.expected != approved_view and (
        body.choice != "keep"
        or body.expected != _review_proof(secret, plugin, uid, key, data, can_apply=False)
    ):
        raise ConflictError("请求已变化")
    if body.choice == "apply":
        row = await _catalog_review(db, uid, plugin, secret, key, data, runtime=runtime)
        if not row["can_apply"]:
            raise ConflictError("请重新预览，无法应用此项")
    receipt = "bridge.v1.receipt." + body.conflict_id
    saved = await store.get_user(db, uid, receipt)
    saved["ack"] = {
        "op_id": saved["ack"]["op_id"],
        "status": "committed" if body.choice == "apply" else "conflict",
        "resolution": body.choice,
    }
    await store.set_user(db, uid, receipt, saved)
    await store.delete_user(db, uid, key)


async def _review(
    db: AsyncSession, uid: int, plugin: str, secret: str, key: str, data: Any, *, lock: bool
) -> tuple[Exchange, TaskSubmission, DavResource | None, dict[str, Any]]:
    device = int(data["device"])
    stmt = select(PluginApiToken).where(PluginApiToken.id == device, PluginApiToken.user_id == uid)
    token = await db.scalar(stmt.with_for_update(read=True) if lock else stmt)
    if not token:
        raise PermissionDeniedError("设备不可用")
    verified = VerifiedPluginApiToken(token.id, uid, "", frozenset(token.scopes))
    ctx = await exchange(
        db, plugin, verified, secret, write=lock, expanded=data["cmd"].get("catalog_scope")
    )
    if not ctx.writable:
        raise PermissionDeniedError("写入授权已变化")
    await ctx.check()
    cmd = TaskSubmission.model_validate(data["cmd"])
    if ctx.scope != cmd.scope or not cmd.base:
        raise PermissionDeniedError("授权范围已改变")
    mapping_key_ = await ctx._mapping(cmd.remote)
    mapping = await ctx._get(mapping_key_)
    r = await ctx._resource(int(cmd.base.id), lock=lock)
    current = (
        ctx._base(r)
        if r and mapping and mapping["id"] == r.id and mapping["generation"] == r.generation
        else None
    )
    can_apply = bool(
        current
        and r
        and data["reason"] == "concurrent"
        and cmd.values
        and cmd.base.version == ctx._version(r, cmd.base.values, cmd.base.state)
        and await ctx._get(ctx._binding(mapping_key_)) == [r.id, r.generation]
        and await ctx._links(r) == [mapping_key_]
    )
    entry = {
        "conflict_id": key[len(_PENDING) :],
        "device": str(device),
        "remote": cmd.remote if current else None,
        "reason": data["reason"],
        "expected": ctx._sign("review", key, current.version if current else None),
        "current": current.values.model_dump() if current else None,
        "incoming": {k: getattr(cmd.values, k) for k in _changed(cmd)}
        if current and cmd.values
        else None,
        "can_apply": can_apply,
    }
    return ctx, cmd, r, entry


async def pending_tasks(
    db: AsyncSession, uid: int, plugin: str, secret: str, after: str
) -> dict[str, Any]:
    """网页仅展示本人的请求。失权的目录请求只保留放弃入口。"""
    table = UserPluginStorage
    rows = (
        await db.execute(
            select(table.key, table.value)
            .where(
                table.user_id == uid,
                table.plugin_id == plugin,
                table.key.startswith(_PENDING),
                table.key > _PENDING + after,
            )
            .order_by(table.key)
            .limit(11)
        )
    ).all()
    items = []
    for key, data in rows[:10]:
        try:
            if "catalog" in data:
                items.append(await _catalog_review(db, uid, plugin, secret, key, data))
                continue
            _, _, _, row = await _review(db, uid, plugin, secret, key, data, lock=False)
            items.append(row)
        except (NotFoundError, PermissionDeniedError):
            continue
    return {"items": items, "next": rows[9].key[len(_PENDING) :] if len(rows) > 10 else None}


async def decide_task(
    db: AsyncSession,
    uid: int,
    plugin: str,
    secret: str,
    body: TaskDecision,
    runtime: RuntimeSettings,
) -> None:
    """本人显式确认后仅写入冲突提出的字段，版本或来源变化时重新核对。"""
    store = PluginStorageService(plugin)
    key = _PENDING + body.conflict_id
    data = await store.get_user(db, uid, key)
    if not data:
        raise ConflictError("冲突已变化")
    if "catalog" in data:
        await _catalog_decision(db, uid, plugin, secret, key, body, runtime)
        return
    ctx, cmd, r, row = await _review(db, uid, plugin, secret, key, data, lock=True)
    if body.expected != row["expected"] or await ctx._get(key) != data:
        raise ConflictError("冲突已变化")
    if body.choice == "apply":
        if not row["can_apply"] or not r or not cmd.values:
            raise ConflictError("不能覆盖该任务")
        current = TaskValues.model_validate(row["current"])
        fresh = await ctx._write(runtime, r, cmd.values, _changed(cmd) - _same(current, cmd.values))
        await ctx._link(fresh, await ctx._mapping(cmd.remote), cmd)
    receipt = "bridge.v1.receipt." + body.conflict_id
    saved = await ctx._get(receipt)
    saved["ack"]["resolution"] = body.choice
    await ctx._put(receipt, saved)
    await store.delete_user(db, uid, key)
    await ctx.check()
