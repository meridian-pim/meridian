"""具名设备计时写入。插件只解析意图，来源、映射、计时和回执由宿主持有。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import any_, func, or_, select, text, tuple_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from meridian.api.deps import ApiPluginPrincipal, ApiSession, require_plugin_scope
from meridian.api.schemas.plugins import DeviceIdentityOut
from meridian.api.schemas.time_records import (
    LinkedTimerAction,
    LinkedTimerOut,
    LinkedTimerReceipt,
    TimerConflictOut,
    TimerConflictsOut,
    TimerCurrentOut,
    TimerDecisionIn,
    TimerResolutionOut,
)
from meridian.core.clock import get_clock
from meridian.core.errors import (
    AuthenticationError,
    ConflictError,
    InvalidPayloadError,
    NotFoundError,
    PermissionDeniedError,
)
from meridian.core.logging import get_logger
from meridian.db.models.audit import AuditLog
from meridian.db.models.calendar_index import CalendarIndex
from meridian.db.models.collection import DavCollection
from meridian.db.models.plugin_api_token import PluginApiToken
from meridian.db.models.plugin_storage import UserPluginStorage
from meridian.db.models.resource import DavResource
from meridian.db.models.time_record import TimeRecord, TimerOperation
from meridian.db.models.user import User
from meridian.domain.plugin_api_tokens.service import PluginApiTokenService, VerifiedPluginApiToken
from meridian.domain.plugin_settings.service import lock_plugin_settings
from meridian.domain.plugin_settings.storage import PluginStorageService
from meridian.domain.time_records.service import TimeRecordService
from meridian.plugins.context import PluginContext
from meridian.plugins.declarations import Declaration
from meridian.plugins.execution import (
    _Access,
    _access,
    execute,
    mapping_key,
    task_source_key,
    timer_access,
)
from meridian.plugins.loader import get_loaded_plugins
from meridian.plugins.sdk import PluginUserContext
from meridian.plugins.worker import WorkerError

log = get_logger(__name__)
_SCOPE = "timer.write"
_Id = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_.:-]{1,128}$")]
_RESERVED = frozenset(
    {
        "source",
        "origin",
        "device",
        "device_id",
        "user_id",
        "plugin_id",
        "token_id",
        "resource_id",
        "record_id",
        "mapping_key",
        "calendar_id",
    }
)


class _Command(BaseModel, strict=True, extra="forbid"):
    op_id: _Id
    link_id: _Id
    remote: str = Field(min_length=1, max_length=512, pattern=r"^[^\x00]+$")
    connection: _Id | None = None
    action: Literal["start", "pause", "resume", "finish", "stop"]
    at: str = Field(pattern=r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{1,6})?(Z|[+-]\d\d:[0-5]\d)$")
    expected_version: int = Field(ge=0, le=2**53 - 1)

    @field_validator("at")
    @classmethod
    def _valid_time(cls, value: str) -> str:
        try:
            datetime.fromisoformat(value).astimezone(UTC)
        except OverflowError as exc:
            raise ValueError("时间超出范围") from exc
        return value

    def fingerprint(self) -> str:
        """对已校验的插件意图去重，保留原始时区与时间精度。"""
        return sha256(self.model_dump_json().encode()).hexdigest()


class _ReadLink(BaseModel, strict=True, extra="forbid"):
    link_id: _Id
    remote: str = Field(min_length=1, max_length=512, pattern=r"^[^\x00]+$")
    connection: _Id | None = None
    after: str = Field(default="0", pattern=r"^(0|[1-9][0-9]{0,18})$")
    limit: int = Field(default=50, ge=1, le=100)


class _Batch(BaseModel, strict=True, extra="forbid"):
    items: list[_Command] = Field(min_length=1, max_length=100)


def _reject_identity(value: object) -> None:
    # 在进入插件前拒绝伪造的宿主字段，避免解析器丢弃字段后误认作合法请求。
    if isinstance(value, dict):
        if any(str(key).lower() in _RESERVED for key in value):
            raise PermissionDeniedError("设备不能指定宿主身份或资源")
        for item in value.values():
            _reject_identity(item)
    elif isinstance(value, list):
        for item in value:
            _reject_identity(item)


@dataclass(frozen=True)
class _TimerSource:
    resource_id: int
    storage_key: str
    identity: dict[str, object]
    persisted: bool


async def _mapped_task(
    session: AsyncSession,
    user: PluginUserContext,
    calendar: int,
    key: str,
    link_id: str,
    *,
    lock: bool = True,
) -> _TimerSource | None:
    """联动链校验资源身份，导入写入仍单独校验原内容 ETag。"""
    mapping = select(UserPluginStorage.value).where(
        UserPluginStorage.user_id == user.user_id,
        UserPluginStorage.plugin_id == user.plugin_id,
        UserPluginStorage.key == key,
    )
    prior = await session.scalar(mapping)
    if (
        not isinstance(prior, dict)
        or type(prior.get("id")) is not int
        or type(prior.get("generation")) is not int
        or not prior.get("etag")
    ):
        return None
    stmt = (
        select(DavResource.id, DavResource.generation, DavResource.uid, DavResource.etag)
        .join(DavCollection, DavCollection.id == DavResource.collection_id)
        .where(
            DavCollection.user_id == user.user_id,
            DavCollection.id == calendar,
            DavCollection.deleted_at.is_(None),
            DavCollection.source_type == "local",
            DavCollection.type == "calendar",
            any_(DavCollection.supported_components) == "VTODO",
            DavResource.component_type == "VTODO",
            DavResource.source_type == "local",
            DavResource.external_source_id.is_(None),
            DavResource.generated_kind.is_(None),
            DavResource.generated_from_id.is_(None),
            DavResource.deleted_at.is_(None),
            DavResource.id == prior["id"],
            DavResource.generation == prior["generation"],
        )
    )
    row = (await session.execute(stmt.with_for_update(read=True) if lock else stmt)).one_or_none()
    if not row or not row.uid:
        return None
    # 先锁定资源再复核宿主映射，保持与旧导入重命名和删除相同的加锁顺序。
    if lock and await session.scalar(mapping.with_for_update(read=True)) != prior:
        return None
    store = PluginStorageService(user.plugin_id)
    storage_key = "timer.v1.source." + sha256(link_id.encode()).hexdigest()
    identity = {
        "key": key,
        "calendar": calendar,
        "id": row.id,
        "generation": row.generation,
        "uid": row.uid,
    }
    pinned = await store.get_user(session, user.user_id, storage_key)
    if pinned is not None:
        if pinned != identity:
            return None
    elif row.generation and await session.scalar(
        select(TimerOperation.id)
        .where(
            TimerOperation.user_id == user.user_id,
            TimerOperation.plugin_id == user.plugin_id,
            TimerOperation.link_id == link_id,
            TimerOperation.version.is_not(None),
        )
        .limit(1)
    ):
        # 升级前的链没有保存开始代次。资源曾被删除时，当前映射也不能证明旧链归属。
        return None
    elif row.etag != prior["etag"]:
        # 新链和升级前尚无身份快照的链，只接受可验证的旧导入或已确认双向来源。
        # 双向编辑不会推进旧导入的覆盖基线。来源缺失时不猜测归属。
        source = await store.get_user(
            session, user.user_id, task_source_key(calendar, row.id, row.generation)
        )
        if (
            not isinstance(source, dict)
            or source.get("key") != key
            or source.get("etag") != row.etag
        ):
            return None
    return _TimerSource(row.id, storage_key, identity, pinned is not None)


def _resolution(row: TimerOperation) -> TimerResolutionOut | None:
    if row.decision not in ("apply", "keep") or row.resolved_at is None:
        return None
    return TimerResolutionOut(
        decision="apply" if row.decision == "apply" else "keep",
        resolved_at=row.resolved_at,
        version=row.version,
        record_id=row.record_id,
    )


def _receipt(row: TimerOperation, *, duplicate: bool = False) -> dict[str, object]:
    result: dict[str, object] = {
        "op_id": row.op_id,
        "link_id": row.link_id,
        "origin": {
            "plugin_id": row.plugin_id,
            "device_id": row.device_id,
            "device_id_text": str(row.device_id),
            "op_id": row.op_id,
        },
    }
    if row.reason is not None:
        result.update(
            status="conflict", conflict_id=row.id, conflict_id_text=str(row.id), reason=row.reason
        )
        if resolution := _resolution(row):
            outcome = resolution.model_dump(mode="json", exclude_none=True)
            if resolution.record_id is not None:
                outcome["record_id_text"] = str(resolution.record_id)
            result["resolution"] = outcome
    else:
        result.update(
            status="duplicate" if duplicate else "committed",
            version=row.version,
            record_id=row.record_id,
            record_id_text=str(row.record_id),
        )
    return result


async def _apply(
    session: AsyncSession,
    op: TimerOperation,
    cmd: _Command,
    head: TimerOperation | None,
    *,
    preview: bool = False,
) -> str | None:
    """只允许一个联动链。原生并行段从不参与候选选择，版本漂移不推测停表意图。"""
    at = op.occurred_at
    if head and at < head.occurred_at:
        return "out_of_order"
    active = head is not None and head.intent["action"] != "finish"
    service = TimeRecordService()
    record: TimeRecord
    if cmd.action == "start":
        if active:
            return "link_busy"
        if cmd.expected_version != 0:
            return "version_mismatch"
        if preview:
            return None
        record = await service.create(
            session, op.user_id, started_at=at, linked_resource_id=op.resource_id
        )
    else:
        if not active or head is None or head.record_id is None:
            return "no_active_link"
        if (head.plugin_id, head.device_id, head.link_id, head.mapping_key, head.resource_id) != (
            op.plugin_id,
            op.device_id,
            op.link_id,
            op.mapping_key,
            op.resource_id,
        ):
            return "link_mismatch"
        if cmd.expected_version != head.version:
            return "version_mismatch"
        if at <= head.occurred_at:
            return "out_of_order"
        stmt = select(TimeRecord).where(
            TimeRecord.user_id == op.user_id, TimeRecord.id == head.record_id
        )
        row = await session.scalar(
            stmt if preview else stmt.with_for_update().execution_options(populate_existing=True)
        )
        if (
            row is None
            or row.timer_version != head.record_version
            or row.linked_resource_id != op.resource_id
            or row.linked_component_type != "VTODO"
            or (row.ended_at is not None and not row.paused)
        ):
            return "native_changed"
        if (cmd.action == "resume" and not row.paused) or (cmd.action == "pause" and row.paused):
            return "state_mismatch"
        if preview:
            return None
        record = await service.transition(
            session,
            row,
            cmd.action,
            row.timer_version,
            replay_at=at,
            at=None,
            goal_polarity=None,
            target_duration_ms=None,
            target=None,
            target_version=None,
            description=None,
            linked_resource_id=None,
        )
    op.version = cmd.expected_version + 1
    op.record_id = record.id
    op.record_version = record.timer_version
    return None


def _successors(
    batch: list[tuple[_Command, TimerOperation]], cursor: TimerOperation, version: int
) -> list[tuple[int, TimerOperation]]:
    """同一版本下所有可能成功的后继，包括排在结束之后的竞争项。"""
    action = "resume" if _state(cursor) == "paused" else "pause"
    return [
        (index, op)
        for index, (cmd, op) in enumerate(batch)
        if not op.reason
        and op.plugin_id == cursor.plugin_id
        and op.device_id == cursor.device_id
        and cmd.link_id == cursor.link_id
        and op.mapping_key == cursor.mapping_key
        and op.resource_id == cursor.resource_id
        and cmd.expected_version == version
        and op.occurred_at > cursor.occurred_at
        and cmd.action in ("finish", action)
    ]


def _flag_competing(
    batch: list[tuple[_Command, TimerOperation]], head: TimerOperation | None
) -> None:
    """只有前一链按顺序、无竞争地结束，下一条开始才是独立操作。"""
    if head and head.intent["action"] != "finish":
        if head.version is None:
            raise InvalidPayloadError("联动计时缺少版本")
        claims = _successors(batch, head, head.version)
    else:
        claims = [
            (index, op)
            for index, (cmd, op) in enumerate(batch)
            if not op.reason
            and cmd.action == "start"
            and cmd.expected_version == 0
            and (head is None or op.occurred_at >= head.occurred_at)
        ]
        if len(claims) < 2:
            return
        index, cursor = claims[0]
        version = 1
        while index < claims[1][0]:
            choices = _successors(batch[index + 1 :], cursor, version)
            if len(choices) != 1:
                break
            offset, cursor = choices[0]
            index += offset + 1
            version += 1
            if cursor.intent["action"] == "finish":
                if index < claims[1][0] and all(
                    start.occurred_at >= cursor.occurred_at for _, start in claims[1:]
                ):
                    return
                break
    if len(claims) > 1:
        for _, claim in claims:
            claim.reason = "ambiguous_batch"


async def _lock_chain(session: AsyncSession, uid: int) -> None:
    # 设备补传和人工处理使用相同的用户级锁，覆盖还没有联动链的情况。
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
        {"key": f"meridian.timer.{uid}"},
    )


async def _head(session: AsyncSession, uid: int) -> TimerOperation | None:
    result: TimerOperation | None = await session.scalar(
        select(TimerOperation)
        .where(
            TimerOperation.user_id == uid,
            or_(TimerOperation.reason.is_(None), TimerOperation.applied_order.is_not(None)),
        )
        .order_by(func.coalesce(TimerOperation.applied_order, TimerOperation.id).desc())
        .limit(1)
    )
    return result


async def _write(
    session: AsyncSession,
    user: PluginUserContext,
    device_id: int,
    item: Declaration,
    access: _Access,
    commands: list[_Command],
) -> list[dict[str, object]]:
    await _lock_chain(session, user.user_id)
    head = await _head(session, user.user_id)
    # 同一操作号可能累积大量不同的冲突，只取原始结果和本次精确重试。
    refs = [(c.op_id, device_id, c.fingerprint()) for c in commands]
    existing = await session.scalars(
        select(TimerOperation).where(
            TimerOperation.user_id == user.user_id,
            TimerOperation.plugin_id == user.plugin_id,
            TimerOperation.op_id.in_([c.op_id for c in commands]),
            or_(
                TimerOperation.reason.is_distinct_from("op_id_reused"),
                tuple_(
                    TimerOperation.op_id, TimerOperation.device_id, TimerOperation.fingerprint
                ).in_(refs),
            ),
        )
    )
    known = {(r.op_id, r.device_id, r.fingerprint): r for r in existing}
    used = {k[0] for k in known}
    # 先识别本批中对同一版本的竞争，不能由列表顺序决定暂停还是结束。
    pending: dict[tuple[str, int, str], tuple[_Command, TimerOperation]] = {}
    first: dict[str, TimerOperation] = {}
    sources: dict[str, _TimerSource] = {}
    for cmd, ref in zip(commands, refs, strict=True):
        if ref in known or ref in pending:
            continue
        op = TimerOperation(
            user_id=user.user_id,
            plugin_id=user.plugin_id,
            device_id=device_id,
            op_id=cmd.op_id,
            link_id=cmd.link_id,
            fingerprint=ref[2],
            occurred_at=datetime.fromisoformat(cmd.at).astimezone(UTC),
            intent=cmd.model_dump(),
        )
        pending[ref] = (cmd, op)
        if cmd.op_id in used or cmd.op_id in first:
            op.reason = "op_id_reused"
            if cmd.op_id in first:
                first[cmd.op_id].reason = "ambiguous_batch"
            continue
        first[cmd.op_id] = op
        try:
            op.mapping_key = mapping_key(item, access, "tasks", cmd.connection, cmd.remote)
        except (PermissionDeniedError, InvalidPayloadError):
            op.reason = "source_unavailable"
            continue
        source = await _mapped_task(session, user, access.calendar, op.mapping_key, op.link_id)
        if not source:
            op.reason = "mapping_unavailable"
            continue
        op.resource_id = source.resource_id
        sources[op.op_id] = source
        if cmd.action == "stop":
            op.reason = "ambiguous_stop"
        elif op.occurred_at > get_clock().now():
            op.reason = "future_time"
        elif head and op.occurred_at <= head.occurred_at and cmd.action != "start":
            op.reason = "out_of_order"
    starts = [c.link_id for c in commands if c.action == "start"]
    used_links = set(
        await session.scalars(
            select(TimerOperation.link_id)
            .where(
                TimerOperation.user_id == user.user_id,
                or_(TimerOperation.reason.is_(None), TimerOperation.applied_order.is_not(None)),
                TimerOperation.link_id.in_(starts),
            )
            .distinct()
        )
    )
    for cmd, op in pending.values():
        if not op.reason and cmd.action == "start" and cmd.link_id in used_links:
            op.reason = "link_reused"
    _flag_competing(list(pending.values()), head)
    results = []
    for cmd, ref in zip(commands, refs, strict=True):
        if ref in known:
            results.append(_receipt(known[ref], duplicate=True))
            continue
        op = pending.pop(ref)[1]
        if op.reason is None:
            op.reason = await _apply(session, op, cmd, head)
        session.add(op)
        await session.flush()
        known[ref] = op
        if op.reason is None:
            source = sources[op.op_id]
            # 仅在合法操作落库时保存身份，失败、查询和重试不建立或改变绑定。
            if not source.persisted:
                await PluginStorageService(user.plugin_id).set_user(
                    session, user.user_id, source.storage_key, source.identity
                )
            head = op
            if cmd.action == "start":
                for later, candidate in pending.values():
                    if (
                        not candidate.reason
                        and later.action == "start"
                        and later.link_id == cmd.link_id
                    ):
                        candidate.reason = "link_reused"
            _flag_competing(list(pending.values()), head)
        results.append(_receipt(op))
    return results


async def _recheck(session: AsyncSession, principal: ApiPluginPrincipal) -> None:
    if not await PluginApiTokenService().is_active(
        session,
        token_id=principal.token_id,
        user_id=principal.user_id,
        key_version=principal.key_version,
    ):
        raise PermissionDeniedError("设备授权已失效")


def register_timer(ctx: PluginContext, item: Declaration) -> None:
    """单独登记写权限，查询回调本身没有写入能力。"""
    ctx.register_api_permission(
        key=_SCOPE,
        title="联动计时补传",
        description="为本插件已映射的待办操作一条联动计时，读取本设备的待处理冲突。",
    )
    router = APIRouter(prefix="/write", dependencies=[Depends(require_plugin_scope(_SCOPE))])

    ctx.register_api_permission(
        key="timer.state",
        title="读取指定联动计时",
        description="仅原设备可读取已映射单条联动的来源、持有方和变化，不能自行接管。",
    )

    @router.post("/timer_state", dependencies=[Depends(require_plugin_scope("timer.state"))])
    async def state(
        session: ApiSession, principal: ApiPluginPrincipal, body: _ReadLink
    ) -> dict[str, object]:
        return await _device_state(session, ctx.info.id, principal, body)

    @router.post("/timer_batch")
    async def batch(
        request: Request,
        session: ApiSession,
        principal: ApiPluginPrincipal,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        user = PluginUserContext(plugin_id=ctx.info.id, user_id=principal.user_id)
        before = await timer_access(session, ctx.info, item, user)
        try:
            _reject_identity(payload)
            result = await execute(
                session,
                request.state.runtime,
                ctx.info,
                item,
                user=user,
                scope="user",
                entry="timer_batch",
                payload=payload,
            )
            commands = _Batch.model_validate(result).items
        except (WorkerError, TimeoutError, OSError, ValueError, RecursionError) as exc:
            raise InvalidPayloadError("计时批次格式无效") from exc
        # execute 已取得用户与设置共享锁并复验授权，直到请求提交前都不能切换来源。
        access = await timer_access(session, ctx.info, item, user)
        if access != before:
            raise PermissionDeniedError("计时来源已改变")
        receipts = await _write(session, user, principal.token_id, item, access, commands)
        await _recheck(session, principal)
        log.info(
            "meridian.plugins.timer_batch",
            plugin_id=ctx.info.id,
            user_id=user.user_id,
            count=len(receipts),
            conflicts=sum(r["status"] == "conflict" for r in receipts),
        )
        return {"items": receipts}

    @router.get("/conflicts")
    async def conflicts(
        session: ApiSession,
        principal: ApiPluginPrincipal,
        after: int = Query(0, ge=0, le=2**63 - 1),
        conflict_id: int | None = Query(None, gt=0, le=2**63 - 1),
    ) -> dict[str, Any]:
        user = PluginUserContext(plugin_id=ctx.info.id, user_id=principal.user_id)
        await session.execute(
            select(User.id).where(User.id == user.user_id).with_for_update(read=True)
        )
        await lock_plugin_settings(session, ctx.info.id, writing=False)
        await timer_access(session, ctx.info, item, user)
        rows = list(
            await session.scalars(
                select(TimerOperation)
                .where(
                    TimerOperation.user_id == user.user_id,
                    TimerOperation.plugin_id == user.plugin_id,
                    TimerOperation.device_id == principal.token_id,
                    TimerOperation.reason.is_not(None),
                    TimerOperation.id > after,
                    TimerOperation.decision.is_(None)
                    if conflict_id is None
                    else TimerOperation.id == conflict_id,
                )
                .order_by(TimerOperation.id)
                .limit(101)
            )
        )
        await _recheck(session, principal)
        return {
            "items": [{**_receipt(row), "intent": row.intent} for row in rows[:100]],
            "next_after": rows[99].id if len(rows) > 100 else None,
            "next_after_text": str(rows[99].id) if len(rows) > 100 else None,
        }

    ctx.register_router(router)


async def _task_title(session: AsyncSession, op: TimerOperation) -> str | None:
    if op.resource_id is None:
        return None
    return await session.scalar(
        select(CalendarIndex.summary)
        .join(DavResource, CalendarIndex.resource_id == DavResource.id)
        .join(DavCollection, DavCollection.id == DavResource.collection_id)
        .where(
            DavCollection.user_id == op.user_id,
            DavCollection.deleted_at.is_(None),
            DavResource.deleted_at.is_(None),
            DavResource.component_type == "VTODO",
            DavResource.id == op.resource_id,
        )
    )


async def _current(session: AsyncSession, head: TimerOperation | None) -> TimerCurrentOut | None:
    if head is None or head.version is None:
        return None
    row = await session.scalar(
        select(TimeRecord).where(
            TimeRecord.id == head.record_id, TimeRecord.user_id == head.user_id
        )
    )
    return TimerCurrentOut(
        task=row.linked_summary if row else None,
        state="missing"
        if not row
        else "paused"
        if row.paused
        else "finished"
        if row.ended_at
        else "running",
        version=head.version,
        started_at=row.started_at if row else None,
        ended_at=row.ended_at if row else None,
        plugin_id=head.plugin_id,
        device_id=_holder(head),
    )


async def _blocked(
    session: AsyncSession, op: TimerOperation, head: TimerOperation | None, *, lock: bool
) -> str | None:
    # 仅重验先到的后续动作。不启动新链，不把争抢、旧版本或模糊停表变成强制操作。
    cmd = _Command.model_validate(op.intent)
    if op.reason not in ("no_active_link", "future_time") or cmd.action not in (
        "pause",
        "resume",
        "finish",
    ):
        return "unsafe"
    if op.occurred_at > get_clock().now():
        return "future_time"
    plugin = get_loaded_plugins().plugins.get(op.plugin_id)
    if not plugin or not isinstance(plugin.module, Declaration):
        return "authorization"
    user = PluginUserContext(user_id=op.user_id, plugin_id=op.plugin_id)
    token = await session.scalar(
        select(PluginApiToken).where(
            PluginApiToken.id == op.device_id, PluginApiToken.user_id == op.user_id
        )
    )
    if (
        not token
        or f"{op.plugin_id}.{_SCOPE}" not in token.scopes
        or not await PluginApiTokenService().is_active(
            session, token_id=op.device_id, user_id=op.user_id
        )
    ):
        return "authorization"
    try:
        access = await timer_access(session, plugin.info, plugin.module, user)
        key = mapping_key(plugin.module, access, "tasks", cmd.connection, cmd.remote)
    except (PermissionDeniedError, NotFoundError, InvalidPayloadError):
        return "authorization"
    if (
        not op.resource_id
        or key != op.mapping_key
        or not (
            source := await _mapped_task(session, user, access.calendar, key, op.link_id, lock=lock)
        )
        or source.resource_id != op.resource_id
    ):
        return "mapping_unavailable"
    return await _apply(session, op, cmd, head, preview=True)


def _revision(op: TimerOperation, head: TimerOperation | None, task: str | None) -> str:
    # 仅用于拒绝陈旧页面，不能代替会话、原设备授权和原生段版本复验。
    return sha256(
        repr((op.id, op.fingerprint, head.id if head else None, task)).encode()
    ).hexdigest()


async def list_timer_conflicts(
    session: AsyncSession, uid: int, after: int, resolved: bool
) -> TimerConflictsOut:
    """按本人查询待处理或历史裁决，来源停用也可查阅和保留现状。"""
    rows = list(
        await session.scalars(
            select(TimerOperation)
            .where(
                TimerOperation.user_id == uid,
                TimerOperation.reason.is_not(None),
                TimerOperation.decision.is_not(None)
                if resolved
                else TimerOperation.decision.is_(None),
                TimerOperation.id > after,
            )
            .order_by(TimerOperation.id)
            .limit(21)
        )
    )
    head = await _head(session, uid)
    items = []
    for op in rows[:20]:
        task = await _task_title(session, op)
        cmd = _Command.model_validate(op.intent)
        items.append(
            TimerConflictOut(
                id=str(op.id),
                task=task,
                plugin_id=op.plugin_id,
                device_id=str(op.device_id),
                action=cmd.action,
                occurred_at=op.occurred_at,
                expected_version=cmd.expected_version,
                reason=op.reason or "",
                revision=_revision(op, head, task),
                blocked=None if resolved else await _blocked(session, op, head, lock=False),
                resolution=_resolution(op),
            )
        )
    return TimerConflictsOut(
        current=await _current(session, head),
        items=items,
        next_after=str(rows[19].id) if len(rows) > 20 else None,
    )


async def decide_timer_conflict(
    session: AsyncSession, uid: int, conflict_id: int, body: TimerDecisionIn
) -> TimerResolutionOut:
    """同人同选择可安全重试。与设备补传同锁、同事务推进联动版本和回执。"""
    stmt = select(TimerOperation).where(
        TimerOperation.user_id == uid,
        TimerOperation.id == conflict_id,
        TimerOperation.reason.is_not(None),
    )
    op = await session.scalar(stmt)
    if op is None:
        raise NotFoundError("计时冲突不存在")
    if body.decision == "apply":
        # 与设备请求保持相同锁序，防止撤权穿过最后一次校验。
        await session.execute(
            select(PluginApiToken.id)
            .where(PluginApiToken.id == op.device_id, PluginApiToken.user_id == uid)
            .with_for_update(read=True)
        )
        await session.execute(select(User.id).where(User.id == uid).with_for_update(read=True))
        await lock_plugin_settings(session, op.plugin_id, writing=False)
    await _lock_chain(session, uid)
    op = await session.scalar(stmt.with_for_update().execution_options(populate_existing=True))
    if op is None:
        raise NotFoundError("计时冲突不存在")
    if result := _resolution(op):
        if result.decision != body.decision:
            raise ConflictError("此冲突已处理，请刷新")
        return result
    head = await _head(session, uid)
    if body.decision == "apply" and await _blocked(session, op, head, lock=True):
        raise ConflictError("授权、任务或计时状态已改变，无法应用")
    if body.revision != _revision(op, head, await _task_title(session, op)):
        raise ConflictError("冲突或联动计时已变化，请刷新")
    if body.decision == "apply":
        reason = await _apply(session, op, _Command.model_validate(op.intent), head)
        if reason or not await PluginApiTokenService().is_active(
            session, token_id=op.device_id, user_id=uid
        ):
            raise ConflictError("计时状态或授权已改变，未应用")
        op.applied_order = await session.scalar(
            text("SELECT nextval(pg_get_serial_sequence('timer_operations', 'id'))")
        )
    op.decision = body.decision
    op.resolved_at = get_clock().now()
    await session.flush()
    log.info("meridian.timer.decision", user_id=uid, conflict_id=op.id, decision=op.decision)
    return TimerResolutionOut(
        decision=body.decision,
        resolved_at=op.resolved_at,
        version=op.version,
        record_id=op.record_id,
    )


# 设备编号来自正数 PAT 主键。网页操作号带设备语法禁止的斜杠，不能与设备回执碰撞。
# device_id 始终是操作后的持有方。0 表示宿主，旧写入路径同样会拒绝任何 PAT 代其操作。
_HOST = 0


def _peer(op: TimerOperation) -> int:
    return op.device_id or int(str(op.intent["peer_id"]))


def _holder(op: TimerOperation) -> str:
    return str(op.device_id) if op.device_id else "meridian"


def _state(op: TimerOperation) -> str:
    if op.intent["action"] == "finish":
        return "finished"
    if op.intent["action"] == "pause" or op.intent.get("paused") is True:
        return "paused"
    return "running"


async def _authorize_peer(
    session: AsyncSession, uid: int, plugin_id: str, peer: int
) -> tuple[Declaration, _Access]:
    # 锁序与设备、人工裁决一致。先锁凭据再锁用户和插件设置，最后才串行化联动。
    scopes = await session.scalar(
        select(PluginApiToken.scopes)
        .where(PluginApiToken.user_id == uid, PluginApiToken.id == peer)
        .with_for_update(read=True)
    )
    if not scopes or not {f"{plugin_id}.timer.write", f"{plugin_id}.timer.state"}.issubset(scopes):
        raise PermissionDeniedError("原设备缺少联动授权")
    await session.execute(select(User.id).where(User.id == uid).with_for_update(read=True))
    await lock_plugin_settings(session, plugin_id, writing=False)
    await _lock_chain(session, uid)
    await _active_peer(session, uid, peer)
    plugin = get_loaded_plugins().plugins.get(plugin_id)
    if not plugin or not isinstance(plugin.module, Declaration):
        raise PermissionDeniedError("原插件不可用")
    user = PluginUserContext(user_id=uid, plugin_id=plugin_id)
    access = await timer_access(session, plugin.info, plugin.module, user)
    if not access.timer_state:
        raise PermissionDeniedError("请本人另行授权读取联动状态与交接")
    return plugin.module, access


async def _active_peer(session: AsyncSession, uid: int, peer: int) -> None:
    if not await PluginApiTokenService().is_active(session, token_id=peer, user_id=uid):
        raise PermissionDeniedError("原设备授权已失效")


async def _verify_source(
    session: AsyncSession, op: TimerOperation, grant: tuple[Declaration, _Access]
) -> None:
    item, access = grant
    user = PluginUserContext(user_id=op.user_id, plugin_id=op.plugin_id)
    key = mapping_key(item, access, "tasks", op.intent.get("connection"), op.intent["remote"])
    if (
        key != op.mapping_key
        or not (source := await _mapped_task(session, user, access.calendar, key, op.link_id))
        or source.resource_id != op.resource_id
    ):
        raise NotFoundError("联动映射不可用")


async def _native_segment(
    session: AsyncSession, op: TimerOperation, *, write: bool = False
) -> TimeRecord | None:
    row = await session.scalar(
        select(TimeRecord)
        .where(TimeRecord.user_id == op.user_id, TimeRecord.id == op.record_id)
        .with_for_update(read=not write)
        .execution_options(populate_existing=True)
    )
    if (
        not row
        or row.timer_version != op.record_version
        or row.linked_resource_id != op.resource_id
        or row.linked_component_type != "VTODO"
        or row.paused != (_state(op) == "paused")
        or (row.ended_at is None) != (_state(op) == "running")
    ):
        return None
    return row


def _change(op: TimerOperation) -> dict[str, object]:
    return {
        "version": str(op.version),
        "segment_id": str(op.record_id),
        "at": op.occurred_at.isoformat(),
        "holder": _holder(op),
        "state": _state(op),
        "action": op.intent["action"],
        "origin": {
            "kind": "meridian" if op.op_id.startswith("web/") else "device",
            "op_id": op.op_id,
            "resolved": op.decision == "apply",
        },
    }


async def _device_state(
    session: AsyncSession, plugin_id: str, principal: ApiPluginPrincipal, body: _ReadLink
) -> dict[str, object]:
    uid, peer = principal.user_id, principal.token_id
    grant = await _authorize_peer(session, uid, plugin_id, peer)
    # 成功的 link_id 在本人范围永不重用。版本只在提交成功或人工应用时递增，
    # 因而延迟应用的旧冲突也不会落在设备已读游标之前。
    chain = select(TimerOperation).where(
        TimerOperation.user_id == uid,
        TimerOperation.plugin_id == plugin_id,
        TimerOperation.link_id == body.link_id,
        TimerOperation.version.is_not(None),
        or_(TimerOperation.reason.is_(None), TimerOperation.applied_order.is_not(None)),
    )
    head = await session.scalar(chain.order_by(TimerOperation.version.desc()).limit(1))
    if (
        not head
        or not head.version
        or _peer(head) != peer
        or head.intent["remote"] != body.remote
        or head.intent.get("connection") != body.connection
    ):
        raise NotFoundError("联动不存在")
    await _verify_source(session, head, grant)
    if int(body.after) > head.version:
        raise ConflictError("游标超过当前联动版本")
    rows = list(
        await session.scalars(
            chain.where(TimerOperation.version > int(body.after))
            .order_by(TimerOperation.version)
            .limit(body.limit + 1)
        )
    )
    if any(
        _peer(r) != peer
        or r.mapping_key != head.mapping_key
        or r.resource_id != head.resource_id
        or r.version != int(body.after) + i
        for i, r in enumerate(rows, 1)
    ):
        raise ConflictError("联动历史不连续")
    page = rows[: body.limit]
    segment = await _native_segment(session, head)
    await _recheck(session, principal)
    return {
        "link_id": body.link_id,
        "plugin_id": plugin_id,
        "peer_id": str(peer),
        "remote": body.remote,
        "connection": body.connection,
        "resource_id": str(head.resource_id),
        "current": _change(head),
        "segment": {
            "id": str(segment.id),
            "started_at": segment.started_at,
            "ended_at": segment.ended_at,
        }
        if segment
        else None,
        "blocked": None if segment else "native_changed",
        "items": [_change(r) for r in page],
        "next_after": str(page[-1].version) if page else body.after,
        "has_more": len(rows) > len(page),
    }


async def get_linked_timer(session: AsyncSession, uid: int) -> LinkedTimerOut | None:
    """只展示本人最近的有效链。撤权和原生漂移时禁止操作。"""
    head = await _head(session, uid)
    if not head or _state(head) == "finished":
        return None
    blocked = None
    segment = None
    try:
        grant = await _authorize_peer(session, uid, head.plugin_id, _peer(head))
        if (await _head(session, uid)) is not head:
            raise ConflictError("联动已变化，请刷新")
        await _verify_source(session, head, grant)
        segment = await _native_segment(session, head)
        if not segment:
            blocked = "native_changed"
    except (PermissionDeniedError, NotFoundError, InvalidPayloadError):
        blocked = "authorization"
    return LinkedTimerOut(
        plugin_id=head.plugin_id,
        link_id=head.link_id,
        peer_id=str(_peer(head)),
        holder=_holder(head),
        version=str(head.version),
        resource_id=str(head.resource_id),
        task=await _task_title(session, head),
        remote=str(head.intent["remote"]),
        connection=str(head.intent["connection"]) if head.intent.get("connection") else None,
        state=_state(head),
        at=head.occurred_at,
        started_at=segment.started_at if segment else None,
        ended_at=segment.ended_at if segment else None,
        blocked=blocked,
    )


def _web_receipt(op: TimerOperation) -> LinkedTimerReceipt:
    return LinkedTimerReceipt(
        op_id=op.op_id[4:], version=str(op.version), holder=_holder(op), state=_state(op)
    )


async def change_linked_timer(
    session: AsyncSession, uid: int, body: LinkedTimerAction
) -> LinkedTimerReceipt:
    """只由本人网页确认，交接在原段上推进版本，暂停、恢复、结束复用领域状态机。"""
    if (
        not body.peer_id.isascii()
        or not body.peer_id.isdigit()
        or len(body.peer_id) > 19
        or not 0 < int(body.peer_id) < 2**63
    ):
        raise InvalidPayloadError("设备标识无效")
    peer = int(body.peer_id)
    grant = await _authorize_peer(session, uid, body.plugin_id, peer)
    op_id = "web/" + body.op_id
    fingerprint = sha256(body.model_dump_json().encode()).hexdigest()
    previous = await session.scalar(
        select(TimerOperation).where(
            TimerOperation.user_id == uid,
            TimerOperation.plugin_id == body.plugin_id,
            TimerOperation.op_id == op_id,
        )
    )
    if previous:
        if previous.fingerprint != fingerprint:
            raise ConflictError("操作编号已使用")
        await _verify_source(session, previous, grant)
        await _active_peer(session, uid, peer)
        return _web_receipt(previous)
    head = await _head(session, uid)
    if (
        not head
        or not head.version
        or _state(head) == "finished"
        or (
            head.plugin_id,
            head.link_id,
            _peer(head),
            _holder(head),
            str(head.version),
            str(head.resource_id),
        )
        != (
            body.plugin_id,
            body.link_id,
            peer,
            body.holder,
            body.expected_version,
            body.resource_id,
        )
    ):
        raise ConflictError("联动、持有方或版本已变化")
    await _verify_source(session, head, grant)
    row = await _native_segment(session, head, write=True)
    action = body.action
    at = get_clock().now()
    device_holds = head.device_id == peer
    if not row or at <= head.occurred_at or (action == "take") != device_holds:
        raise ConflictError("当前持有方或计时状态不允许此操作")
    op = TimerOperation(
        user_id=uid,
        plugin_id=head.plugin_id,
        device_id=peer if action == "return" else _HOST,
        op_id=op_id,
        link_id=head.link_id,
        resource_id=head.resource_id,
        mapping_key=head.mapping_key,
        fingerprint=fingerprint,
        occurred_at=at,
        intent={
            "peer_id": str(peer),
            "connection": head.intent.get("connection"),
            "remote": head.intent["remote"],
            "action": action,
        },
    )
    if action == "take" or action == "return":
        # 不截断原段，也不创建第二条计时。原生编辑器的旧版本同时失效。
        row.timer_version += 1
        flag_modified(row, "updated_at")
        op.intent["paused"] = row.paused
        op.record_id, op.record_version, op.version = row.id, row.timer_version, head.version + 1
    else:
        cmd = _Command(
            op_id=body.op_id,
            link_id=head.link_id,
            remote=str(head.intent["remote"]),
            action=action,
            at=at.isoformat(),
            expected_version=head.version,
        )
        if await _apply(session, op, cmd, head):
            raise ConflictError("当前联动状态不允许此操作")
    session.add(op)
    await session.flush()
    await _active_peer(session, uid, peer)
    log.info("meridian.timer.handoff", user_id=uid, action=action, version=op.version)
    return _web_receipt(op)


async def device_identity(
    session: AsyncSession, plugin_id: str, token: VerifiedPluginApiToken
) -> DeviceIdentityOut:
    """在当前凭据、用户与授权范围内确认联动设备，不推断物理设备或旧队列归属。"""
    plugin = get_loaded_plugins().get(plugin_id)
    if (
        not plugin
        or not isinstance(plugin.module, Declaration)
        or not (plugin.module.timer_write or plugin.module.task_sync)
    ):
        raise NotFoundError("插件不存在")
    uid = token.user_id
    await lock_plugin_settings(session, plugin_id, writing=False)
    user = PluginUserContext(user_id=uid, plugin_id=plugin_id)
    access = await _access(session, plugin.info, plugin.module, user, "user")
    calendar = await session.scalar(
        select(DavCollection)
        .where(
            DavCollection.user_id == uid,
            DavCollection.id == access.calendar,
            DavCollection.deleted_at.is_(None),
            DavCollection.type == "calendar",
            DavCollection.source_type == "local",
        )
        .with_for_update(read=True)
    )
    if not calendar or "VTODO" not in calendar.supported_components:
        raise PermissionDeniedError("设备来源不可用")
    can_tasks = access.tasks_read and f"{plugin_id}.tasks.read" in token.scopes
    can_timer = access.timer_write and f"{plugin_id}.timer.write" in token.scopes
    catalog = access.effective_catalog(plugin_id, token.scopes)
    if not (can_timer or can_tasks or catalog):
        raise PermissionDeniedError("设备未授权")
    required = {
        "timer.state": can_timer and access.timer_state,
        "timer.write": can_timer,
        "tasks.read": can_tasks,
        "tasks.write": can_tasks and access.tasks_write,
    }
    scopes = sorted(
        p.scope
        for p in plugin.context.api_permissions
        if p.scope in token.scopes
        and (p.key in catalog if p.key.startswith("catalog.") else required.get(p.key, True))
    )
    # 仅判断本次签发类型，不返回旧令牌 ID。审计可能已清理，不能将缺失推断为首次签发。
    action = await session.scalar(
        select(AuditLog.action)
        .where(
            AuditLog.user_id == uid,
            AuditLog.target_type == "plugin_api_token",
            (
                (AuditLog.action == "plugin_api_tokens.issue")
                & (AuditLog.target_id == token.token_id)
            )
            | (
                (AuditLog.action == "plugin_api_tokens.rotate")
                & (AuditLog.detail["new_token_id"].astext == str(token.token_id))
            ),
        )
        .order_by(AuditLog.id.desc())
        .limit(1)
    )
    row = await session.get(PluginApiToken, token.token_id)
    if not row or not await PluginApiTokenService().is_active(
        session, token_id=token.token_id, user_id=uid
    ):
        raise AuthenticationError("设备凭据已失效")
    result = DeviceIdentityOut(
        user_id=str(uid),
        device_id=str(token.token_id),
        plugin_id=plugin_id,
        scopes=scopes,
        expires_at=row.expires_at,
        key_version=row.key_version,
        issuance="rotated"
        if row.key_version > 1 or action == "plugin_api_tokens.rotate"
        else "issued"
        if action == "plugin_api_tokens.issue"
        else "unknown",
    )
    if catalog:
        from meridian.plugins.task_sync import catalog_scope

        result.catalog_scope = catalog_scope(plugin_id, uid, token.token_id, access.calendar)
    if can_tasks:
        from meridian.plugins.task_sync import task_scope

        result.task_scope = task_scope(plugin_id, uid, token.token_id, access.calendar)
    return result
