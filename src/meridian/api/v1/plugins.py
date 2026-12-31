"""用户侧插件列表、启用状态与设置。"""

from __future__ import annotations

from fastapi import APIRouter, Request, Response

from meridian.api.deps import ApiSession, ApiUser, rest_write_meta, verify_device_pat
from meridian.api.schemas.plugins import (
    BoardMove,
    DeviceIdentityOut,
    MilestoneIn,
    PluginEnabledPatchIn,
    PluginListOut,
    PluginRunStateOut,
    PluginSettingsOut,
    PluginSettingsPatchIn,
    PluginSummaryOut,
    ProjectBoardIn,
    ProjectBoardOut,
    ProjectPageIn,
    ProjectPageOut,
    TimelineIn,
    TimelineOut,
)
from meridian.api.v1.admin_plugins import _patch_tuples, _setting_out
from meridian.core.errors import NotFoundError, PermissionDeniedError
from meridian.db.models.plugin_storage import UserPluginRunState
from meridian.domain.plugin_settings.service import PluginSettingsService, PluginSummary
from meridian.domain.plugin_settings.storage import PluginStorageService
from meridian.plugins.declarations import Declaration
from meridian.plugins.loader import get_loaded_plugins
from meridian.plugins.project_page import (
    move_board_task,
    read_board,
    read_project_page,
    read_timeline,
    save_milestone,
)
from meridian.plugins.sdk import PluginUserContext
from meridian.plugins.timer import device_identity

router = APIRouter(prefix="/plugins", tags=["plugins"])


@router.get("", summary="当前用户可见的插件")
async def list_plugins(session: ApiSession, user: ApiUser) -> PluginListOut:
    items = await PluginSettingsService().user_summaries(session, user.id)
    states = await PluginStorageService.list_run_states(
        session, user.id, [item.id for item in items]
    )
    return PluginListOut(items=[_summary(item, states.get(item.id)) for item in items])


@router.patch("/{plugin_id}/enabled", summary="设置当前用户的插件启用状态")
async def patch_plugin_enabled(
    plugin_id: str,
    body: PluginEnabledPatchIn,
    session: ApiSession,
    user: ApiUser,
) -> PluginSummaryOut:
    """仅改登录用户的开关。"""
    item = await PluginSettingsService().set_user_enabled(
        session, plugin_id, user.id, enabled=body.enabled
    )
    return _summary(item, await PluginStorageService(item.id).get_run_state(session, user.id))


def _summary(item: PluginSummary, state: UserPluginRunState | None) -> PluginSummaryOut:
    result = PluginSummaryOut.model_validate(item, from_attributes=True)
    loaded = get_loaded_plugins().get(item.id)
    if loaded is not None and loaded.context.user_sync is not None:
        result.can_sync = True
    if (
        loaded
        and item.enabled
        and isinstance(loaded.module, Declaration)
        and loaded.module.project_page
    ):
        result.project_page = loaded.module.project_page.title
    if state is not None:
        result.run_state = PluginRunStateOut.model_validate(state, from_attributes=True)
    return result


@router.post("/{plugin_id}/sync", summary="为当前用户执行插件同步")
async def sync_plugin(
    plugin_id: str, request: Request, session: ApiSession, user: ApiUser
) -> PluginSummaryOut:
    """仅允许本人触发实例和用户均启用的插件回调。"""
    from meridian.plugins.operations import PluginUserOperations

    loaded = get_loaded_plugins().get(plugin_id)
    if loaded is None or loaded.context.user_sync is None:
        raise NotFoundError("插件同步不可用")
    items = await PluginSettingsService().user_summaries(session, user.id)
    item = next((entry for entry in items if entry.id == plugin_id and entry.enabled), None)
    if item is None:
        raise NotFoundError("插件同步不可用")
    if item.requires_authorization:
        raise PermissionDeniedError("请在个人设置中授权插件")
    ctx = PluginUserContext(plugin_id=plugin_id, user_id=user.id)
    status = await PluginUserOperations(ctx).run_sync(
        session, request.state.runtime, loaded.context.user_sync
    )
    if loaded.context.v2_scopes:
        items = await PluginSettingsService().user_summaries(session, user.id)
        current = next((entry for entry in items if entry.id == plugin_id), None)
        if current is None:
            raise NotFoundError("插件同步不可用")
        item = current
    result = PluginSummaryOut.model_validate(item, from_attributes=True)
    result.can_sync = True
    result.run_state = PluginRunStateOut.model_validate(status, from_attributes=True)
    return result


@router.get("/{plugin_id}/settings", summary="插件用户侧设置")
async def list_plugin_settings(
    plugin_id: str,
    session: ApiSession,
    user: ApiUser,
) -> PluginSettingsOut:
    entries = await PluginSettingsService().list_user(session, plugin_id, user_id=user.id)
    return PluginSettingsOut(items=[_setting_out(entry) for entry in entries])


@router.patch("/{plugin_id}/settings", summary="写入插件用户侧设置")
async def patch_plugin_settings(
    plugin_id: str,
    body: PluginSettingsPatchIn,
    session: ApiSession,
    user: ApiUser,
) -> PluginSettingsOut:
    entries = await PluginSettingsService().patch_user(
        session,
        plugin_id,
        _patch_tuples(body.items),
        user_id=user.id,
    )
    return PluginSettingsOut(items=[_setting_out(entry) for entry in entries])


@router.post("/{plugin_id}/project-page", summary="本人已授权的声明式项目页面")
async def project_page(
    plugin_id: str, body: ProjectPageIn, response: Response, session: ApiSession, user: ApiUser
) -> ProjectPageOut:
    """只允许网页会话，业务投影不进入离线缓存。"""
    response.headers["Cache-Control"] = "private, no-store"
    return await read_project_page(session, user.id, plugin_id, body)


@router.post("/{plugin_id}/project-board", summary="读取项目状态看板")
async def project_board(
    plugin_id: str, body: ProjectBoardIn, response: Response, session: ApiSession, user: ApiUser
) -> ProjectBoardOut:
    """按本人显式选择的项目与日历返回看板。"""
    response.headers["Cache-Control"] = "private, no-store"
    return await read_board(session, user.id, plugin_id, body)


@router.post(
    "/{plugin_id}/project-board/status", summary="本人确认修改单条待办状态", status_code=204
)
async def board_status(
    plugin_id: str, body: BoardMove, request: Request, session: ApiSession, user: ApiUser
) -> None:
    """仅限本人网页会话，复用原生写入事务。"""
    await move_board_task(
        session, user.id, plugin_id, body, request.state.runtime, rest_write_meta(request, user)
    )


@router.post("/{plugin_id}/project-timeline", summary="读取项目排期")
async def project_timeline(
    plugin_id: str, body: TimelineIn, response: Response, session: ApiSession, user: ApiUser
) -> TimelineOut:
    """仅供授权网页展示，逐页核验当前范围。"""
    response.headers["Cache-Control"] = "private, no-store"
    return await read_timeline(session, user.id, plugin_id, body)


@router.post(
    "/{plugin_id}/project-timeline/milestone", summary="保存单个项目里程碑", status_code=204
)
async def milestone(plugin_id: str, body: MilestoneIn, session: ApiSession, user: ApiUser) -> None:
    """仅本人网页可保存扩展记录。"""
    await save_milestone(session, user.id, plugin_id, body)


@router.get("/{plugin_id}/device/identity", summary="自查当前联动设备的本人授权")
async def get_device_identity(
    plugin_id: str, request: Request, session: ApiSession
) -> DeviceIdentityOut:
    """宿主本地验证，不进入插件回调，不接受网页会话。"""
    token = await verify_device_pat(request, session, plugin_id)
    return await device_identity(session, plugin_id, token)
