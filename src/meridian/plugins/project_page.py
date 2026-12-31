"""声明式项目页面 v1。授权与查询均在宿主执行，插件进程不接收业务行。"""

import json
from dataclasses import dataclass, replace
from datetime import UTC, timedelta
from hashlib import sha256
from typing import Any

from sqlalchemy import select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.api.schemas.plugins import (
    BoardCard,
    BoardColumn,
    BoardMove,
    BoardStatus,
    BoardTarget,
    MilestoneIn,
    PageSection,
    ProjectBoardIn,
    ProjectBoardOut,
    ProjectEntry,
    ProjectMetric,
    ProjectPageIn,
    ProjectPageOut,
    TimelineIn,
    TimelineOut,
    TimelineRow,
)
from meridian.api.v1.typed_resources import lock_owned_resource
from meridian.core.clock import get_clock
from meridian.core.errors import (
    ConflictError,
    InvalidPayloadError,
    NotFoundError,
    PermissionDeniedError,
)
from meridian.core.settings_registry import SettingValue
from meridian.db.models.plugin_storage import UserPluginStorage
from meridian.db.models.resource import DavResource
from meridian.db.models.task_organization import TaskProject
from meridian.db.models.user import User
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.plugin_settings.service import lock_plugin_settings
from meridian.domain.resources.schemas import WriteMeta
from meridian.domain.tasks.schemas import PartialTaskFields
from meridian.domain.tasks.write import TaskWriteService
from meridian.formats.ical.structure import find_main_components, parse_tree
from meridian.plugins.declarations import Declaration, ProjectPage, grant_key, page_projects
from meridian.plugins.loader import get_loaded_plugins
from meridian.plugins.sdk import PluginUserContext

# 每个资源只有一个主索引行。只读取本地原生资源，任何覆盖（包括实例隐藏）
# 都保守排除整个系列。关联工时也必须经同一可见集核验，禁止使用旧标题快照。
_SOURCES = """
WITH projects AS (
    SELECT id, name FROM task_projects
    WHERE user_id = :uid AND id = ANY(CAST(:projects AS bigint[]))
), visible AS (
    SELECT r.id, r.component_type AS kind, l.project_id, l.parent_id, l.project_version,
           r.generation, r.etag, r.updated_at, c.id AS calendar_id, c.name AS calendar,
           (r.source_type = 'local' AND r.external_source_id IS NULL AND
            'VTODO' = ANY(c.supported_components)) AS writable, i.completed_utc,
           i.is_recurring, i.status, i.percent_complete, i.dtstart_utc, i.due_utc, i.dtend_utc, i.dtstart_local, i.dtend_local,
           i.is_all_day, left(i.summary, 240) AS title, length(i.summary)>240 AS long_title
    FROM dav_resources r
    JOIN dav_collections c ON c.id = r.collection_id
    JOIN calendar_index i ON i.resource_id = r.id AND i.collection_id = c.id
        AND i.component_type = r.component_type
    LEFT JOIN task_links l ON l.resource_id = r.id AND l.user_id = :uid
    WHERE c.user_id = :uid AND c.type = 'calendar' AND c.source_type = 'local'
      AND c.deleted_at IS NULL AND r.deleted_at IS NULL
      AND c.id = ANY(CAST(:calendars AS bigint[]))
      AND r.uid IS NOT NULL AND r.generated_kind IS NULL AND r.generated_from_id IS NULL
      AND ((:tasks AND r.component_type = 'VTODO') OR (:events AND r.component_type = 'VEVENT'))
      AND NOT EXISTS (
          SELECT 1 FROM calendar_overlays o
          WHERE o.user_id = :uid AND o.collection_id = c.id AND o.uid = r.uid
      )
)
"""
_MEMBERS = """
, members AS (
    SELECT v.*, (upper(coalesce(status,'')) = 'COMPLETED' OR coalesce(percent_complete,0) = 100) AS done
    FROM visible v JOIN projects p ON p.id = v.project_id
    WHERE kind <> 'VTODO' OR upper(coalesce(status,'')) <> 'CANCELLED'
), work AS (
    SELECT t.id, t.project_id, t.started_at, left(t.description,240) AS title,
           floor(extract(epoch FROM least(coalesce(t.ended_at, :now), :stop)
                  - greatest(t.started_at, :start))) AS seconds
    FROM time_records t JOIN projects p ON p.id = t.project_id
    WHERE :time AND t.user_id = :uid AND t.started_at < :stop
      AND coalesce(t.ended_at, :now) > :start
      AND ((:independent AND t.linked_resource_id IS NULL
            AND t.linked_component_type IS NULL AND t.linked_summary IS NULL)
        OR EXISTS (SELECT 1 FROM visible v
                   WHERE v.id = t.linked_resource_id AND v.kind = t.linked_component_type
                     AND (v.project_id IS NULL OR v.project_id IN (SELECT id FROM projects))))
)
"""
_VISIBLE = _SOURCES + _MEMBERS

# 先按资源筛选叶子，再分别聚合工时，避免父子展开、重复实例或多表连接放大秒数。
_SUMMARY = """
, parents AS (
    SELECT DISTINCT project_id, parent_id FROM members
    WHERE kind = 'VTODO' AND NOT is_recurring AND parent_id IS NOT NULL
), metrics AS (
    SELECT m.project_id,
        count(*) FILTER (WHERE kind = 'VTODO' AND is_recurring) AS recurring,
        count(*) FILTER (WHERE kind = 'VEVENT') AS events,
        count(*) FILTER (WHERE kind = 'VTODO' AND NOT is_recurring
                         AND (:all_tasks OR a.parent_id IS NULL)) AS total,
        count(*) FILTER (WHERE kind = 'VTODO' AND NOT is_recurring AND done
                         AND (:all_tasks OR a.parent_id IS NULL)) AS completed
    FROM members m LEFT JOIN parents a ON a.project_id = m.project_id AND a.parent_id = m.id
    GROUP BY m.project_id
), hours AS (
    SELECT project_id, sum(seconds) AS seconds FROM work WHERE seconds > 0 GROUP BY project_id
)
SELECT p.id, p.name, m.completed, m.total, m.recurring, m.events, h.seconds FROM projects p
LEFT JOIN metrics m ON m.project_id = p.id LEFT JOIN hours h ON h.project_id = p.id
WHERE (CAST(:project AS bigint) = 0 OR p.id = :project) ORDER BY p.id
"""

_RESOURCE_ROWS = """
SELECT id, title, is_recurring AS recurring, is_all_day AS all_day,
       CASE WHEN kind = 'VTODO' THEN done END AS completed,
       CASE WHEN kind = 'VTODO' THEN coalesce(due_utc, dtstart_utc) ELSE dtstart_utc END AS at
FROM members WHERE project_id = :project AND kind = :kind AND id > :after
ORDER BY id LIMIT :size
"""
_WORK_ROWS = """
SELECT id, title, started_at AS at, seconds FROM work
WHERE project_id = :project AND seconds > 0 AND id > :after ORDER BY id LIMIT :size
"""


@dataclass
class _PageAccess:
    page: ProjectPage
    projects: list[int]
    allowed: list[PageSection]
    sections: list[PageSection]
    calendars: list[int]
    values: dict[str, SettingValue]

    @property
    def timeline(self) -> bool:
        return (
            "projects.timeline.read" in self.page.capabilities
            and self.values.get("sdk_timeline_read") is True
            and bool({"tasks", "events"}.intersection(self.sections))
        )

    @property
    def milestones_writable(self) -> bool:
        return (
            self.timeline
            and "projects.milestones.write" in self.page.capabilities
            and self.values.get("sdk_milestones_write") is True
        )

    @property
    def board(self) -> bool:
        return "tasks" in self.sections and "projects.board.read" in self.page.capabilities


async def _page_access(session: AsyncSession, uid: int, plugin_id: str) -> _PageAccess:
    loaded = get_loaded_plugins().get(plugin_id)
    if not loaded or not isinstance(loaded.module, Declaration) or not loaded.module.project_page:
        raise NotFoundError("页面不可用")
    page = loaded.module.project_page
    await lock_plugin_settings(session, plugin_id, writing=False)
    values = await PluginUserContext(plugin_id=plugin_id, user_id=uid).get_settings(session)
    if (
        values.get(grant_key(loaded.module)) is not True
        or values.get("sdk_page_summary") is not True
    ):
        raise PermissionDeniedError("请本人授权项目汇总")
    projects = page_projects(values.get("sdk_page_projects"))
    allowed = [k for k in page.sections if values.get("sdk_page_" + k) is True]
    detail = "projects.detail.read" in page.capabilities and values.get("sdk_page_detail") is True
    sections = allowed if detail else []
    calendars = values.get("sdk_page_calendars")
    if not projects or not allowed or not isinstance(calendars, list) or len(calendars) > 50:
        raise PermissionDeniedError("请选择项目和资源范围")
    return _PageAccess(page, projects, allowed, sections, calendars, values)


async def read_project_page(
    session: AsyncSession, uid: int, plugin_id: str, body: ProjectPageIn
) -> ProjectPageOut:
    """仅本人网页可读。每次翻页和跳转复验插件、个人设置与原生资源。"""
    if (
        not body.start.tzinfo
        or not body.end.tzinfo
        or not timedelta(0) < body.end - body.start <= timedelta(days=366)
    ):
        raise InvalidPayloadError("请选择最多 366 天的带时区时间窗")
    access = await _page_access(session, uid, plugin_id)
    page, projects, allowed, sections, calendars, values = (
        access.page,
        access.projects,
        access.allowed,
        access.sections,
        access.calendars,
        access.values,
    )
    if body.project_id is not None:
        if (
            not sections
            or body.project_id not in projects
            or (body.section and body.section not in sections)
        ):
            raise PermissionDeniedError("项目明细不可用")
    elif body.section or body.after != "0":
        raise InvalidPayloadError("请指定项目")
    section = (body.section or sections[0]) if body.project_id else None
    params = {
        "uid": uid,
        "projects": projects,
        "calendars": calendars,
        "project": body.project_id or 0,
        "tasks": "tasks" in allowed,
        "events": "events" in allowed,
        "time": "time" in allowed,
        "independent": values.get("sdk_page_independent") is True,
        "all_tasks": page.progress == "all",
        "now": get_clock().now(),
        "start": body.start.astimezone(UTC),
        "stop": body.end.astimezone(UTC),
    }
    result = ProjectPageOut(
        title=page.title,
        progress=page.progress,
        board=access.board,
        timeline=access.timeline,
        sections=sections,
        projects=[],
        section=section,
    )
    for row in (await session.execute(text(_VISIBLE + _SUMMARY), params)).mappings():
        metric = ProjectMetric(id=row.id, name=row.name)
        if "tasks" in allowed:
            metric.completed, metric.total, metric.recurring = (
                row.completed or 0,
                row.total or 0,
                row.recurring or 0,
            )
        if "events" in allowed:
            metric.events = row.events or 0
        if "time" in allowed:
            metric.seconds = int(row.seconds or 0)
        result.projects.append(metric)
    if section is not None:
        if not result.projects:
            raise NotFoundError("项目不可用")
        params.update(
            kind="VTODO" if section == "tasks" else "VEVENT",
            after=int(body.after),
            size=body.limit + 1,
        )
        query = _WORK_ROWS if section == "time" else _RESOURCE_ROWS
        rows = (await session.execute(text(_VISIBLE + query), params)).mappings().all()
        for row in rows[: body.limit]:
            result.entries.append(
                ProjectEntry.model_validate({**row, "id": str(row.id), "title": row.title or ""})
            )
        if len(rows) > body.limit:
            result.next_after = result.entries[-1].id
    return result


_ONE_TASK = " SELECT * FROM tasks WHERE id=:rid"
_BOARD_SIZE = 12
_COLUMNS: tuple[BoardStatus, ...] = (
    "NEEDS-ACTION",
    "IN-PROCESS",
    "COMPLETED",
    "CANCELLED",
    "OTHER",
)
_LANES = """
, tasks AS (
    SELECT v.*,
      CASE WHEN upper(status) = 'CANCELLED' THEN 'CANCELLED'
           WHEN upper(status) = 'COMPLETED' OR percent_complete = 100 THEN 'COMPLETED'
           WHEN upper(status) = 'IN-PROCESS' THEN 'IN-PROCESS'
           WHEN upper(coalesce(status, '')) IN ('','NEEDS-ACTION') THEN 'NEEDS-ACTION'
           ELSE 'OTHER' END AS lane
    FROM visible v JOIN projects p ON p.id=v.project_id WHERE v.kind='VTODO'
)
"""
_BOARD_SOURCE = _SOURCES + _LANES
# 对授权后的整列计数，随后才截取每列自己的页。最后一页缩水时回到有效页。
_RANKED = """
, ranked AS (
    SELECT t.*, row_number() OVER (PARTITION BY lane ORDER BY id) AS pos,
           count(*) OVER (PARTITION BY lane) AS total
    FROM tasks t
), paged AS (
    SELECT ranked.*, least((total-1)/:size,
           coalesce((CAST(:pages AS jsonb) ->> lane)::bigint,0)) AS page
    FROM ranked
)
SELECT c.*, p.id AS visible_parent, left(p.title,100) AS parent_title
FROM paged c LEFT JOIN tasks p ON c.parent_id=p.id
WHERE c.pos > c.page*:size AND c.pos <= (c.page+1)*:size
ORDER BY c.pos
"""
_BOARD_ROWS = _BOARD_SOURCE + _RANKED


async def _board_scope(
    session: AsyncSession, uid: int, plugin_id: str, project: int
) -> tuple[dict[str, object], set[int]]:
    access = await _page_access(session, uid, plugin_id)
    if not access.board or project not in access.projects:
        raise PermissionDeniedError("未授权此项目看板")
    writes: set[int] = set()
    selected = access.values.get("sdk_board_calendars")
    if (
        "projects.task_status.write" in access.page.capabilities
        and access.values.get("sdk_board_write") is True
        and isinstance(selected, list)
    ):
        writes = set(selected).intersection(access.calendars)
    return {
        "projects": [project],
        "uid": uid,
        "calendars": access.calendars,
        "tasks": True,
        "events": False,
    }, writes


def _revision(row: Any) -> str:
    # 更新时间可区分内容恢复到原值的情况。项目版本单独递增，移动日历也使快照失效。
    snapshot = (
        row.id,
        row.generation,
        row.etag,
        row.updated_at.isoformat(),
        row.calendar_id,
        row.project_id,
        row.project_version,
    )
    return sha256(repr(snapshot).encode()).hexdigest()


def _targets(row: Any, writes: set[int]) -> list[BoardTarget]:
    if row.calendar_id not in writes or not row.writable or row.is_recurring:
        return []
    status = (row.status or "").upper()
    if row.lane == "COMPLETED":
        if status not in ("", "COMPLETED", "NEEDS-ACTION", "IN-PROCESS"):
            return []
        if status == "COMPLETED" and row.percent_complete not in (None, 100):
            return []
        return ["NEEDS-ACTION"]
    if row.completed_utc or row.lane in ("CANCELLED", "OTHER"):
        return []
    return ["IN-PROCESS" if row.lane == "NEEDS-ACTION" else "NEEDS-ACTION", "COMPLETED"]


async def read_board(
    session: AsyncSession, uid: int, plugin_id: str, body: ProjectBoardIn
) -> ProjectBoardOut:
    """返回一个项目的可见列，重复系列只展示主记录。"""
    params, writes = await _board_scope(session, uid, plugin_id, body.project_id)
    if any(n < 0 or n > 2**53 - 1 for n in body.pages.values()):
        raise InvalidPayloadError("看板页码无效")
    params.update(size=_BOARD_SIZE, pages=json.dumps(body.pages))
    columns = {lane: BoardColumn(status=lane) for lane in _COLUMNS}
    for row in (await session.execute(text(_BOARD_ROWS), params)).mappings():
        column = columns[row.lane]
        column.page, column.total = row.page, row.total
        column.cards.append(
            BoardCard(
                id=str(row.id),
                title=(row.title or "") + ("…" if row.long_title else ""),
                calendar=row.calendar,
                parent_id=str(row.visible_parent) if row.visible_parent else None,
                parent_title=row.parent_title,
                due=row.due_utc,
                all_day=row.is_all_day,
                recurring=row.is_recurring,
                revision=_revision(row),
                targets=_targets(row, writes),
            )
        )
    return ProjectBoardOut(
        size=_BOARD_SIZE,
        writable=bool(writes),
        columns=[c for c in columns.values() if c.total or c.status not in ("OTHER", "CANCELLED")],
    )


async def move_board_task(
    session: AsyncSession,
    uid: int,
    plugin_id: str,
    body: BoardMove,
    runtime: RuntimeSettings,
    meta: WriteMeta,
) -> None:
    """在授权锁与原生资源锁内检查快照，只补丁一条无重复的本地待办。"""
    params, writes = await _board_scope(session, uid, plugin_id, body.project_id)
    rid = int(body.id)
    if not writes or rid >= 2**63:
        raise PermissionDeniedError("没有待办状态修改授权")
    params["rid"] = rid
    stmt = text(_BOARD_SOURCE + _ONE_TASK)
    before = (await session.execute(stmt, params)).mappings().one_or_none()
    if not before or before.calendar_id not in writes:
        raise PermissionDeniedError("待办不在授权范围")
    resource = await session.scalar(
        select(DavResource).where(
            DavResource.id == rid,
            DavResource.collection_id == before.calendar_id,
            DavResource.deleted_at.is_(None),
        )
    )
    if not resource:
        raise ConflictError("待办已移动或删除")
    locked = await lock_owned_resource(session, uid, resource)
    row = (await session.execute(stmt, params)).mappings().one_or_none()
    if not row or _revision(row) != body.revision or body.target not in _targets(row, writes):
        raise ConflictError("待办已变化或不能这样切换状态")
    # 历史 DAV 资源可能包含多个主组件或游离实例，不能对它们套用整系列更新。
    tree = parse_tree(locked.raw_data, require_single_root=True)
    mains = find_main_components(tree)
    if (
        len(mains) != 1
        or mains[0].name != "VTODO"
        or any(
            mains[0].get(k) is not None
            for k in ("RRULE", "RDATE", "EXDATE", "RECURRENCE-ID", "EXRULE")
        )
        or any(len(mains[0].get_all(k)) > 1 for k in ("STATUS", "PERCENT-COMPLETE", "COMPLETED"))
    ):
        raise ConflictError("复杂待办请在原生详情中核对")
    writer = TaskWriteService(runtime)
    guarded = replace(meta, if_match=locked.etag, overlay_writes=False)
    if body.target == "COMPLETED":
        await writer.complete(session, uid, rid, guarded)
    else:
        fields = (
            PartialTaskFields(status=body.target, percent_complete=0, completed=None)
            if row.lane == "COMPLETED"
            else PartialTaskFields(status=body.target)
        )
        await writer.update(session, uid, rid, fields, guarded)


async def _timeline_access(
    session: AsyncSession, uid: int, plugin_id: str, project: int
) -> _PageAccess:
    access = await _page_access(session, uid, plugin_id)
    if (
        not access.timeline
        or project not in access.projects
        or not await session.scalar(
            select(TaskProject.id)
            .where(TaskProject.user_id == uid, TaskProject.id == project)
            .with_for_update(read=True)
        )
    ):
        raise PermissionDeniedError("未授权此项目时间线")
    return access


# 冒号不在插件 SDK 可写的键字符集内。用户与插件由复合主键隔离。
def _prefix(project: int) -> str:
    return f":milestone:v1:{project}:"


async def save_milestone(
    session: AsyncSession, uid: int, plugin_id: str, body: MilestoneIn
) -> None:
    """仅写宿主保留键。版本 0 仅插入，其余版本在同一条 UPDATE 中比较并递增。"""
    access = await _timeline_access(session, uid, plugin_id, body.project_id)
    if not access.milestones_writable:
        raise PermissionDeniedError("里程碑写入未授权")
    if not body.title.strip():
        raise InvalidPayloadError("里程碑名称不能为空")
    key = _prefix(body.project_id) + body.id
    data = {
        "title": body.title.strip(),
        "target": body.target.isoformat(),
        "done": body.done,
        "revision": body.revision + 1,
    }
    table = UserPluginStorage
    if not body.revision:
        stmt = (
            insert(table)
            .values(plugin_id=plugin_id, user_id=uid, key=key, value=data)
            .on_conflict_do_nothing()
            .returning(table.key)
        )
        result = await session.scalar(stmt)
    else:
        result = await session.scalar(
            update(table)
            .where(
                table.plugin_id == plugin_id,
                table.user_id == uid,
                table.key == key,
                table.value["revision"].as_integer() == body.revision,
            )
            .values(value=data, updated_at=get_clock().now())
            .returning(table.key)
        )
    if result is None:
        raise ConflictError("里程碑已变化，请重新读取")


_TIMELINE_SIZE = 25
# 图以民用日为单位。事件的结束时间为开区间，待办到期日则包含当天。
# 仅有 DUE 的原生索引也会将 DUE 填入 DTSTART，同一时刻保守显示为节点。
_SCHEDULE_ROWS = """
, spans AS (
    SELECT v.*,
      CASE WHEN kind='VTODO' AND dtstart_utc=due_utc THEN NULL
           WHEN is_all_day THEN dtstart_local::date
           ELSE (dtstart_utc AT TIME ZONE :zone)::date END AS first_day,
      -- DATE 的原始民用日起点在索引里。DUE 单独存在时两者相同；跨日时
      -- 按两个本地午夜的日差取整，吸收夏令时偏差，不套用用户后来更换的时区。
      CASE WHEN kind='VTODO' AND is_all_day THEN
              dtstart_local::date + round(extract(epoch FROM due_utc-dtstart_utc)/86400)::int
           WHEN kind='VTODO' THEN (due_utc AT TIME ZONE :zone)::date
           WHEN dtend_utc>dtstart_utc AND is_all_day THEN dtend_local::date-1
           WHEN dtend_utc>dtstart_utc THEN ((dtend_utc-interval '1 microsecond') AT TIME ZONE :zone)::date
      END AS last_day
    FROM visible v JOIN projects p ON p.id=v.project_id
    WHERE upper(coalesce(status,'')) <> 'CANCELLED'
), items AS (
    SELECT CASE WHEN kind='VTODO' THEN 'tasks' ELSE 'events' END AS kind,
        id::text AS id, coalesce(title,'') || CASE WHEN long_title THEN '…' ELSE '' END AS title,
        calendar, first_day AS start, last_day AS "end",
        CASE WHEN NOT is_all_day AND first_day IS NOT NULL THEN dtstart_utc END AS start_at,
        CASE WHEN NOT is_all_day AND last_day IS NOT NULL
            THEN CASE WHEN kind='VTODO' THEN due_utc ELSE dtend_utc END END AS end_at,
        is_all_day AS all_day,
        (upper(coalesce(status,''))='COMPLETED' OR coalesce(percent_complete,0)=100) AS done,
        NULL::bigint AS revision, is_recurring AS series
    FROM spans
    UNION ALL
    SELECT 'milestones', right(key,32), value->>'title', NULL, NULL,
        (value->>'target')::date, NULL, NULL, false, (value->>'done')::boolean,
        (value->>'revision')::bigint, false
    FROM user_plugin_storage
    WHERE user_id=:uid AND plugin_id=:plugin AND starts_with(key,:prefix)
), filtered AS (
    SELECT *,row_number() OVER (ORDER BY coalesce(start,"end"),kind,id) AS pos,
        count(*) OVER () AS total
    FROM items
    WHERE CASE CAST(:view AS text)
        WHEN 'series' THEN series
        WHEN 'milestones' THEN kind='milestones'
        WHEN 'unscheduled' THEN NOT series AND start IS NULL AND "end" IS NULL
        ELSE NOT series AND coalesce(start,"end")<=:last AND coalesce("end",start)>=:first END
), paged AS (
    SELECT *,least((total-1)/:size,CAST(:page AS bigint)) AS page FROM filtered
)
SELECT * FROM paged WHERE pos>page*:size AND pos<=(page+1)*:size ORDER BY pos
"""


async def read_timeline(
    session: AsyncSession, uid: int, plugin_id: str, body: TimelineIn
) -> TimelineOut:
    """按授权后整组计数。重复系列不推算实例或日期。"""
    access = await _timeline_access(session, uid, plugin_id, body.project_id)
    if not 0 <= (body.last - body.first).days < 366:
        raise InvalidPayloadError("请选择不超过 366 天的范围")
    params = {
        "uid": uid,
        "projects": [body.project_id],
        "calendars": access.calendars,
        "tasks": "tasks" in access.sections,
        "events": "events" in access.sections,
        "zone": await session.scalar(select(User.default_tzid).where(User.id == uid)),
        "plugin": plugin_id,
        "prefix": _prefix(body.project_id),
        "size": _TIMELINE_SIZE,
        **body.model_dump(),
    }
    result = TimelineOut(
        writable=access.milestones_writable, total=0, page=0, size=_TIMELINE_SIZE, rows=[]
    )
    for row in (await session.execute(text(_SOURCES + _SCHEDULE_ROWS), params)).mappings():
        result.total, result.page = row.total, row.page
        entry = TimelineRow.model_validate(row)
        if row.series:
            entry.start = entry.end = entry.start_at = entry.end_at = None
        result.rows.append(entry)
    return result
