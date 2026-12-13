"""内置 kitchen-sink 示例：把宿主钩子都挂一遍。

不访问网络、不读密钥、不调用 ``PluginContext.host`` / SDK、不建日历或 sidecar 表。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from meridian.api.deps import ApiPluginPrincipal, require_plugin_scope
from meridian.core.job_registry import JobDescriptor
from meridian.core.live import publish
from meridian.core.logging import get_logger
from meridian.core.settings_registry import SettingDescriptor, SettingType
from meridian.domain.search.schemas import PluginSearchHit, SearchQuery
from meridian.jobs.context import JobContext
from meridian.plugins.context import PluginContext

PLUGIN_NAME = "Example"
PLUGIN_VERSION = "0.1.0"

JOB_NAME = "plugin.example.tick"
SEARCH_KIND = "plugin_example_ping"
LIVE_KIND = "plugin_example_ping"

log = get_logger(__name__)


class ExampleStatusOut(BaseModel):
    id: str
    version: str
    enabled: bool


def _maybe_publish(user_id: object) -> None:
    if isinstance(user_id, int) and not isinstance(user_id, bool):
        publish(user_id, [LIVE_KIND])


async def tick(ctx: JobContext) -> None:
    """未调度的示意任务：打日志；payload 带 ``user_id`` 时发 live。"""
    log.info("meridian.plugins.example.tick", job=ctx.job_name)
    _maybe_publish(ctx.payload.get("user_id"))


def ping() -> dict[str, str]:
    return {"pong": "ok"}


def query_ping(parsed: SearchQuery, session: object) -> list[PluginSearchHit]:
    del session
    text = (parsed.query or "").casefold()
    if "plugin_example_ping" not in text:
        return []
    return [
        PluginSearchHit(
            plugin_id="example",
            kind=SEARCH_KIND,
            id="ping",
            title="Example ping",
            href="/app/settings/plugins/example",
            snippet="in-tree kitchen-sink",
            score=1.0,
        )
    ]


def register(ctx: PluginContext) -> None:
    ctx.register_api_permission(
        key="status.read",
        title="读取示例插件状态",
        description="允许客户端读取示例插件的状态接口。",
    )
    ctx.register_admin_setting(
        SettingDescriptor(
            key="verbose",
            type=SettingType.BOOL,
            default=False,
            description="示例：是否输出更详细的日志",
        )
    )
    ctx.register_admin_setting(
        SettingDescriptor(
            key="label",
            type=SettingType.STR,
            default="example",
            description="示例：管理侧显示名",
        )
    )
    ctx.register_user_setting(
        SettingDescriptor(
            key="show_badge",
            type=SettingType.BOOL,
            default=True,
            description="示例：是否在界面显示徽章",
        )
    )
    ctx.register_job(
        JobDescriptor(
            name=JOB_NAME,
            title="Example tick",
            description="示例任务：默认不调度，可手动入队",
            default_cron=None,
        ),
        tick,
    )

    router = APIRouter()

    @router.get(
        "/status",
        summary="Example plugin status",
        dependencies=[Depends(require_plugin_scope("status.read"))],
    )
    def get_status(principal: ApiPluginPrincipal) -> ExampleStatusOut:
        """返回示例插件状态和当前启用状态。"""
        _maybe_publish(principal.user_id)
        return ExampleStatusOut(
            id=ctx.info.id,
            version=PLUGIN_VERSION,
            enabled=ctx.is_enabled(),
        )

    ctx.register_router(router)
    ctx.register_mcp_tool("ping", ping, description="Example ping", write=False)
    ctx.register_search_kind(SEARCH_KIND, query_ping)
    ctx.register_live_kind(LIVE_KIND)
