"""用户侧提醒设置 API。"""

from __future__ import annotations

from fastapi import APIRouter, Response

from meridian.api.deps import ApiSession, ApiUser
from meridian.api.schemas.reminders import ReminderSettingsIn, ReminderSettingsOut
from meridian.domain.reminders.service import ReminderService

router = APIRouter(prefix="/reminders", tags=["reminders"])


@router.get("/settings", summary="读取提醒提供商与类型设置")
async def get_reminder_settings(session: ApiSession, user: ApiUser) -> ReminderSettingsOut:
    """返回注册的提醒提供商、类型、模板和用户开关。"""
    return ReminderSettingsOut.model_validate(
        await ReminderService().get_settings(session, user.id)
    )


@router.post(
    "/test",
    status_code=204,
    summary="发送提醒测试消息",
    response_class=Response,
)
async def send_test_reminder(session: ApiSession, user: ApiUser) -> Response:
    """将一条测试提醒排入当前用户启用的提供商队列。"""
    await ReminderService().send_test(session, user.id)
    return Response(status_code=204)


@router.put("/settings", summary="更新提醒提供商与类型设置")
@router.patch("/settings", summary="增量更新提醒提供商与类型设置")
async def update_reminder_settings(
    body: ReminderSettingsIn,
    session: ApiSession,
    user: ApiUser,
) -> ReminderSettingsOut:
    """合并更新用户提醒配置并保留未知插件条目。"""
    providers = [item.model_dump(exclude_unset=True) for item in body.providers]
    types = [item.model_dump(exclude_unset=True) for item in body.types]
    settings = await ReminderService().patch_settings(
        session,
        user.id,
        providers=providers,
        types=types,
    )
    return ReminderSettingsOut.model_validate(settings)
