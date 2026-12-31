"""声明式项目页面 v1。授权与查询均在宿主执行，插件进程不接收业务行。"""

from datetime import UTC, timedelta

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.api.schemas.plugins import ProjectEntry, ProjectMetric, ProjectPageIn, ProjectPageOut
from meridian.core.clock import get_clock
from meridian.core.errors import InvalidPayloadError, NotFoundError, PermissionDeniedError
from meridian.domain.plugin_settings.service import lock_plugin_settings
from meridian.plugins.declarations import Declaration, grant_key, page_projects
from meridian.plugins.loader import get_loaded_plugins
from meridian.plugins.sdk import PluginUserContext

# 每个资源只有一个主索引行。只读取本地原生资源，任何覆盖（包括实例隐藏）
# 都保守排除整个系列。关联工时也必须经同一可见集核验，禁止使用旧标题快照。
_VISIBLE = """
WITH projects AS (
    SELECT id, name FROM task_projects
    WHERE user_id = :uid AND id = ANY(CAST(:projects AS bigint[]))
), visible AS (
    SELECT r.id, r.component_type AS kind, l.project_id, l.parent_id,
           i.is_recurring, i.status, i.percent_complete, i.dtstart_utc, i.due_utc,
           i.is_all_day, left(i.summary, 240) AS title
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
), members AS (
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
        title=page.title, progress=page.progress, sections=sections, projects=[], section=section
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
