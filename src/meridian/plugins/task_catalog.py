"""设备项目与标签交换。所有范围、映射及确认均由宿主持有。"""

from typing import Any

from sqlalchemy import String, literal_column, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.api.schemas.plugins import (
    CatalogBase,
    CatalogIntent,
    CatalogLookup,
    CatalogScan,
    CatalogSubmission,
)
from meridian.core.errors import ConflictError, InvalidPayloadError, NotFoundError
from meridian.db.models.jobs import JobQueueItem
from meridian.db.models.resource import DavResource
from meridian.db.models.tag import ResourceTag, Tag
from meridian.db.models.task_organization import TaskProject
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.resources.schemas import WriteMeta
from meridian.domain.resources.service import ResourceService
from meridian.domain.tags.repository import TagRepository
from meridian.domain.tags.schemas import normalize_tag_name
from meridian.domain.tasks import organization
from meridian.formats.fold import canonical_bytes, unfold
from meridian.formats.ical.structure import escape_text, find_main_components, parse_tree, split_csv
from meridian.plugins.task_sync import Exchange, _hash


async def options(db: AsyncSession, uid: int) -> dict[str, list[dict[str, str]]]:
    """网页本人的选择器，不经设备接口，不包含使用次数。"""
    projects = await db.execute(
        select(TaskProject.id, TaskProject.name)
        .where(TaskProject.user_id == uid)
        .order_by(TaskProject.name)
    )
    tags = await db.execute(
        select(Tag.id, Tag.display_name).where(Tag.user_id == uid).order_by(Tag.sort_order, Tag.id)
    )
    return {
        kind: [{"id": str(i), "name": n} for i, n in rows]
        for kind, rows in (("projects", projects), ("tags", tags))
    }


def _object_key(ctx: Exchange, kind: str, rid: int) -> str:
    return "catalog.v1.object." + _hash([ctx.scope, kind, rid])


def _remote_key(ctx: Exchange, cmd: CatalogIntent) -> str:
    return "catalog.v1.remote." + _hash([ctx.scope, cmd.kind, cmd.remote])


async def _object(
    ctx: Exchange, kind: str, rid: int, *, lock: bool = False
) -> tuple[Tag | TaskProject, CatalogBase] | None:
    table = Tag if kind == "tags" else TaskProject
    if rid not in (ctx.tags if kind == "tags" else ctx.projects):
        return None
    # 行版本不外发。原生界面改名后再改回也须重新预览。
    stmt = (
        select(table, literal_column("xmin::text", type_=String()))
        .where(table.user_id == ctx.uid, table.id == rid)
        .execution_options(populate_existing=True)
    )
    row = (await ctx.db.execute(stmt.with_for_update() if lock else stmt)).one_or_none()
    if not row:
        return None
    obj, revision = row
    name = obj.display_name if isinstance(obj, Tag) else obj.name
    if len(name) > 255:
        return None
    version = ctx._sign("catalog-object", kind, rid, name, revision)
    return obj, CatalogBase(id=str(rid), name=name, version=version)


async def _project(ctx: Exchange, kind: str, rid: int) -> dict[str, Any] | None:
    row = await _object(ctx, kind, rid)
    if not row:
        return None
    mapping = await ctx._get(_object_key(ctx, kind, rid)) or {}
    return {
        "base": row[1].model_dump(),
        "remote": mapping.get("remote"),
        "origin_op_id": mapping.get("op") if mapping.get("version") == row[1].version else None,
    }


async def lookup(ctx: Exchange, body: CatalogLookup) -> dict[str, Any]:
    """按当前授权复核单项，不读取或确认增量游标。"""
    ctx.require_catalog(body)
    row = await _project(ctx, body.kind, int(body.id))
    if row is None:
        raise NotFoundError("目录对象不可用")
    return row


async def changes(ctx: Exchange, body: CatalogScan) -> dict[str, Any]:
    """先按本人选择过滤，再使用设备专属游标。"""
    ctx.require_catalog(body)
    table = Tag if body.kind == "tags" else TaskProject
    allowed = ctx.tags if body.kind == "tags" else ctx.projects

    async def load(after: int) -> list[int]:
        return list(
            await ctx.db.scalars(
                select(table.id)
                .where(table.user_id == ctx.uid, table.id.in_(allowed), table.id > after)
                .order_by(table.id)
                .limit(body.limit + 1)
            )
        )

    async def project(rid: int) -> dict[str, Any] | None:
        return await _project(ctx, body.kind, rid)

    return await ctx.page(body, "objects." + body.kind, load, project)


def _confirmation(ctx: Exchange, cmd: CatalogIntent) -> str:
    return ctx._sign("catalog-confirm", cmd.model_dump(include=set(CatalogIntent.model_fields)))


async def _tag_busy(ctx: Exchange) -> bool:
    # 原生改写作业按名称跨资源处理，运行期间不修改标签。
    return bool(
        await ctx.db.scalar(
            select(JobQueueItem.id)
            .where(
                JobQueueItem.job_name == "tags.rewrite",
                JobQueueItem.state.in_(("pending", "running", "waiting")),
                JobQueueItem.payload["user_id"].astext == str(ctx.uid),
            )
            .limit(1)
        )
    )


async def _indexed(ctx: Exchange, rid: int) -> dict[str, int]:
    rows = await ctx.db.execute(
        select(Tag.name, Tag.id)
        .join(ResourceTag, Tag.id == ResourceTag.tag_id)
        .where(ResourceTag.resource_id == rid, Tag.user_id == ctx.uid)
    )
    return dict(rows.tuples().all())


def _category_patch(raw: str, index: dict[str, int], tag: Tag, adding: bool) -> str | None:
    # 结构化 PATCH 会重新序列化整个组件。这里只拼接已验证的单个逻辑行。
    lines = unfold(raw)
    if canonical_bytes(raw).decode() != raw or lines.count("END:VTODO") != 1:
        return None
    props = find_main_components(parse_tree(raw, require_single_root=True))[0].get_all("CATEGORIES")
    positions = [
        n for n, line in enumerate(lines) if line.upper().startswith(("CATEGORIES:", "CATEGORIES;"))
    ]
    if len(props) > 1 or len(positions) != len(props) or (props and props[0].params):
        return None

    def render(values: list[str]) -> str:
        return "CATEGORIES:" + ",".join(map(escape_text, values))

    values = split_csv(props[0].value) if props else []
    if props and (not values or lines[positions[0]] != render(values)):
        return None
    names = list(map(normalize_tag_name, values))
    if len(set(names)) != len(names) or set(names) != index.keys() or (tag.name in index) == adding:
        return None
    if (
        tag.display_name.strip() != tag.display_name
        or normalize_tag_name(tag.display_name) != tag.name
        or (not adding and index[tag.name] != tag.id)
    ):
        return None
    if adding:
        values.append(tag.display_name)
    else:
        values.pop(names.index(tag.name))
    pos = positions[0] if positions else lines.index("END:VTODO")
    lines[pos : pos + len(props)] = [render(values)] if values else []
    updated = canonical_bytes("\r\n".join(lines)).decode()
    return updated if unfold(updated) == lines else None


async def _associate(
    ctx: Exchange,
    cmd: CatalogIntent,
    obj: Tag | TaskProject | None,
    runtime: RuntimeSettings | None,
) -> bool:
    if not cmd.task or cmd.remote or cmd.name:
        raise InvalidPayloadError("请指定已绑定待办和单项关联")
    adding = cmd.action == "assign"
    if (adding or cmd.kind == "tags") != bool(obj):
        raise InvalidPayloadError("请核对目标对象")
    key = await ctx._mapping(cmd.task.remote)
    prior = await ctx._get(key)
    r = await ctx._resource(int(cmd.task.id), lock=runtime is not None)
    if not r or not prior or not (base := ctx._base(r)):
        return False
    if (
        (prior["id"], prior["generation"]) != (r.id, r.generation)
        or await ctx._get(ctx._binding(key)) != [r.id, r.generation]
        or await ctx._links(r) != [key]
    ):
        return False
    links = await ctx.associations(r, base)
    if links["version"] != cmd.task.version:
        return False
    if isinstance(obj, Tag):
        before = await _indexed(ctx, r.id)
        raw = _category_patch(r.raw_data, before, obj, adding)
        if not raw or await _tag_busy(ctx):
            return False
        if runtime:
            await _write_categories(ctx, r, runtime, raw, set(before.values()) ^ {obj.id})
    else:
        target = obj.id if obj else None
        previous, revision = await organization.resource_project(ctx.db, ctx.uid, r)
        if previous == target:
            return False
        if runtime:
            await organization.bind_resource(
                ctx.db, ctx.uid, r.id, "VTODO", target, revision=revision
            )
    return True


async def _write_categories(
    ctx: Exchange, r: DavResource, runtime: RuntimeSettings, raw: str, expected: set[int]
) -> None:
    result = await ResourceService(runtime).put(
        ctx.db,
        collection_id=ctx.cal,
        href=r.href,
        raw_data=raw,
        meta=WriteMeta(actor_id=ctx.uid, if_match=r.etag, overlay_writes=False),
    )
    await ctx.db.flush()
    fresh = await ctx._resource(r.id)
    if (
        result.created
        or result.resource_id != r.id
        or not fresh
        or fresh.raw_data != raw
        or set((await _indexed(ctx, r.id)).values()) != expected
    ):
        raise ConflictError("无法保真更新分类")


async def _create(ctx: Exchange, kind: str, name: str) -> Tag | TaskProject:
    if kind == "projects":
        return await organization.create_project(ctx.db, ctx.uid, name)
    order = await TagRepository().next_sort_order(ctx.db, ctx.uid)
    tag = await ctx.db.scalar(
        insert(Tag)
        .values(user_id=ctx.uid, name=normalize_tag_name(name), display_name=name, sort_order=order)
        .on_conflict_do_nothing()
        .returning(Tag)
    )
    if not tag:
        raise ConflictError("无法创建标签")
    return tag


async def _execute(ctx: Exchange, cmd: CatalogIntent, runtime: RuntimeSettings | None) -> bool:
    """预览与确认复用相同的校验。只有确认持有写锁和运行时。"""
    obj = None
    writing = runtime is not None
    if cmd.base:
        row = await _object(ctx, cmd.kind, int(cmd.base.id), lock=writing)
        if not row or cmd.base != row[1]:
            return False
        obj = row[0]
    if cmd.action in ("assign", "unassign"):
        return await _associate(ctx, cmd, obj, runtime)
    if (
        cmd.task
        or not cmd.remote
        or not cmd.remote.strip()
        or (cmd.action == "create") != (obj is None)
        or (cmd.action == "bind") != (cmd.name is None)
    ):
        raise InvalidPayloadError("对象意图字段不匹配")
    if cmd.name and cmd.name.strip() != cmd.name:
        raise InvalidPayloadError("请核对名称首尾空白")
    remote_key = _remote_key(ctx, cmd)
    prior = await ctx._get(remote_key)
    mapping = await ctx._get(_object_key(ctx, cmd.kind, obj.id)) if obj else None
    if cmd.action == "rename":
        if (
            not obj
            or not cmd.name
            or prior != str(obj.id)
            or not mapping
            or mapping["remote"] != cmd.remote
        ):
            return False
        if isinstance(obj, Tag) and await ctx.db.scalar(
            select(ResourceTag.resource_id).where(ResourceTag.tag_id == obj.id).limit(1)
        ):
            return False
    elif prior or mapping:
        return False
    if cmd.kind == "tags" and cmd.name and await _tag_busy(ctx):
        return False
    if not writing:
        return True
    if not obj and cmd.name:
        obj = await _create(ctx, cmd.kind, cmd.name)
    elif obj and cmd.name:
        if isinstance(obj, Tag):
            obj.display_name = cmd.name
            obj.name = normalize_tag_name(cmd.name)
        else:
            obj.name = cmd.name
        await ctx.db.flush()
    if not obj or not isinstance(cmd, CatalogSubmission):
        raise InvalidPayloadError("缺少对象确认")
    current = await _object(ctx, cmd.kind, obj.id)
    await ctx._put(remote_key, str(obj.id))
    await ctx._put(
        _object_key(ctx, cmd.kind, obj.id),
        {"remote": cmd.remote, "op": cmd.op_id, "version": current[1].version if current else None},
    )
    return True


async def preview(ctx: Exchange, cmd: CatalogIntent) -> dict[str, Any]:
    """预览不消耗操作号，也不建立绑定。"""
    ctx.require_catalog(cmd)
    if not await _execute(ctx, cmd, None):
        return {"plan": "unavailable"}
    return {"plan": cmd.action, "confirmation": _confirmation(ctx, cmd)}


async def submit(ctx: Exchange, cmd: CatalogSubmission, runtime: RuntimeSettings) -> dict[str, Any]:
    """回执不携带目录内容。余下冲突交给本人网页处理。"""
    ctx.require_catalog(cmd)
    op = _hash([ctx.device, cmd.op_id])
    receipt = "bridge.v1.receipt." + op
    digest = _hash(["catalog", cmd.model_dump()])
    prior = await ctx._get(receipt)
    if prior:
        if prior["hash"] != digest:
            raise ConflictError("操作号已用于不同意图")
        return {**prior["ack"], "duplicate": True}
    if cmd.confirmation != _confirmation(ctx, cmd):
        raise ConflictError("请先核对本次预览")
    # 唯一性约束覆盖所有个人对象。设备不能借回执探测未授权名称。
    if cmd.action in ("create", "rename"):
        status = "pending"
    else:
        status = "committed" if await _attempt(ctx, cmd, runtime) else "conflict"
    ack = {"status": status, "op_id": cmd.op_id}
    if status != "committed":
        ack["reason"] = "catalog_review" if status == "pending" else "catalog_changed"
        await ctx._put(
            "bridge.v1.pending." + op, {"catalog": cmd.model_dump(), "device": ctx.device}
        )
    await ctx._put(receipt, {"hash": digest, "ack": ack})
    return {**ack, "duplicate": False}


async def _attempt(ctx: Exchange, cmd: CatalogSubmission, runtime: RuntimeSettings) -> bool:
    try:
        async with ctx.db.begin_nested():
            return await _execute(ctx, cmd, runtime)
    except ConflictError:
        return False
    except IntegrityError as exc:
        if getattr(exc.orig, "sqlstate", None) != "23505":
            raise
        return False


async def approve_name(
    ctx: Exchange, cmd: CatalogSubmission, runtime: RuntimeSettings | None
) -> bool:
    """仅本人网页可核实名字可用性。实际提交还需原始确认及最新基线。"""
    if (
        cmd.action not in ("create", "rename")
        or not cmd.name
        or cmd.confirmation != _confirmation(ctx, cmd)
    ):
        return False
    table = Tag if cmd.kind == "tags" else TaskProject
    name = normalize_tag_name(cmd.name) if cmd.kind == "tags" else cmd.name
    duplicate = await ctx.db.scalar(
        select(table.id).where(table.user_id == ctx.uid, table.name == name)
    )
    if duplicate and (not cmd.base or str(duplicate) != cmd.base.id):
        return False
    if runtime:
        return await _attempt(ctx, cmd, runtime)
    return await _execute(ctx, cmd, None)
