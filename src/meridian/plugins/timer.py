"""具名设备计时写入。插件只解析意图，来源、映射、计时和回执由宿主持有。"""

from __future__ import annotations

from datetime import UTC, datetime
from hashlib import sha256
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import or_, select, text, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.api.deps import ApiPluginPrincipal, ApiSession, require_plugin_scope
from meridian.core.clock import get_clock
from meridian.core.errors import InvalidPayloadError, NotFoundError, PermissionDeniedError
from meridian.core.logging import get_logger
from meridian.db.models.collection import DavCollection
from meridian.db.models.plugin_storage import UserPluginStorage
from meridian.db.models.resource import DavResource
from meridian.db.models.time_record import TimeRecord, TimerOperation
from meridian.db.models.user import User
from meridian.domain.plugin_api_tokens.service import PluginApiTokenService
from meridian.domain.plugin_settings.service import lock_plugin_settings
from meridian.domain.time_records.service import TimeRecordService
from meridian.plugins.context import PluginContext
from meridian.plugins.declarations import Declaration
from meridian.plugins.execution import _Access, execute, mapping_key, timer_access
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


async def _mapped_task(
    session: AsyncSession, user: PluginUserContext, calendar: int, key: str
) -> int | None:
    prior = await session.scalar(
        select(UserPluginStorage.value).where(
            UserPluginStorage.user_id == user.user_id,
            UserPluginStorage.plugin_id == user.plugin_id,
            UserPluginStorage.key == key,
        )
    )
    if not isinstance(prior, dict):
        return None
    # import_task 的映射只由宿主写入。普通插件存储强制带 user. 前缀。
    resource_id = await session.scalar(
        select(DavResource.id)
        .join(DavCollection, DavCollection.id == DavResource.collection_id)
        .where(
            DavCollection.user_id == user.user_id,
            DavCollection.id == calendar,
            DavCollection.deleted_at.is_(None),
            DavCollection.source_type == "local",
            DavResource.component_type == "VTODO",
            DavResource.deleted_at.is_(None),
            DavResource.id == prior["id"],
            DavResource.generation == prior["generation"],
            DavResource.etag == prior["etag"],
        )
        .with_for_update(read=True)
    )
    return int(resource_id) if resource_id is not None else None


def _receipt(row: TimerOperation, *, duplicate: bool = False) -> dict[str, object]:
    result: dict[str, object] = {
        "op_id": row.op_id,
        "link_id": row.link_id,
        "origin": {"plugin_id": row.plugin_id, "device_id": row.device_id, "op_id": row.op_id},
    }
    if row.reason is not None:
        result.update(status="conflict", conflict_id=row.id, reason=row.reason)
    else:
        result.update(
            status="duplicate" if duplicate else "committed",
            version=row.version,
            record_id=row.record_id,
        )
    return result


async def _apply(
    session: AsyncSession, op: TimerOperation, cmd: _Command, head: TimerOperation | None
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
        try:
            row = (await service.lock_records(session, op.user_id, [head.record_id]))[
                head.record_id
            ]
        except NotFoundError:
            return "native_changed"
        if (
            row.timer_version != head.record_version
            or row.linked_resource_id != op.resource_id
            or row.linked_component_type != "VTODO"
            or (row.ended_at is not None and not row.paused)
        ):
            return "native_changed"
        if (cmd.action == "resume" and not row.paused) or (cmd.action == "pause" and row.paused):
            return "state_mismatch"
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
    action = "resume" if cursor.intent["action"] == "pause" else "pause"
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


async def _write(
    session: AsyncSession,
    user: PluginUserContext,
    device_id: int,
    item: Declaration,
    access: _Access,
    commands: list[_Command],
) -> list[dict[str, object]]:
    # 不同 PAT 和不同插件也要串行检查同一用户的联动链，含首次启动的空集。
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
        {"key": f"meridian.timer.{user.user_id}"},
    )
    head = await session.scalar(
        select(TimerOperation)
        .where(TimerOperation.user_id == user.user_id, TimerOperation.reason.is_(None))
        .order_by(TimerOperation.id.desc())
        .limit(1)
    )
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
        op.resource_id = await _mapped_task(session, user, access.calendar, op.mapping_key)
        if op.resource_id is None:
            op.reason = "mapping_unavailable"
        elif cmd.action == "stop":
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
                TimerOperation.reason.is_(None),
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
        session, token_id=principal.token_id, user_id=principal.user_id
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
                )
                .order_by(TimerOperation.id)
                .limit(101)
            )
        )
        await _recheck(session, principal)
        return {
            "items": [{**_receipt(row), "intent": row.intent} for row in rows[:100]],
            "next_after": rows[99].id if len(rows) > 100 else None,
        }

    ctx.register_router(router)
