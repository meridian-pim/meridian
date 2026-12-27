"""提醒 outbox 的并发领取、隔离投递与失败重试。"""

from __future__ import annotations

from asyncio import Semaphore, gather, timeout
from datetime import datetime, timedelta
from typing import Any, cast

from sqlalchemy import delete, or_, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from meridian.core.clock import get_clock
from meridian.core.logging import get_logger
from meridian.db.models.reminder_notification import ReminderNotification, ReminderProviderDelivery
from meridian.db.models.user_reminder_setting import UserReminderSetting
from meridian.db.session import session_scope
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.plugin_settings.service import PluginSettingsService
from meridian.domain.reminders.registry import (
    DIRECT_PLUGIN_PREFIX,
    DIRECT_REMINDER_TYPE,
    ReminderMessage,
    ReminderProvider,
    ReminderProviderContext,
    registered_reminder_providers,
    registered_reminder_types,
)
from meridian.plugins.context import plugin_is_enabled
from meridian.plugins.names import PLUGIN_KIND_PREFIX

log = get_logger(__name__)

_CLAIM_LEASE = timedelta(minutes=5)
_MAX_CONCURRENCY = 20
_NOTIFICATION_RETENTION = timedelta(days=7)
_SEND_TIMEOUT_SECONDS = 30


async def purge_expired_notifications(
    session: AsyncSession,
    *,
    now: datetime | None = None,
) -> int:
    """终止超过 7 天的待投递项，并删除到期提醒正文。"""
    cutoff = (now or get_clock().now()) - _NOTIFICATION_RETENTION
    expired_notifications = select(ReminderNotification.id).where(
        ReminderNotification.created_at < cutoff
    )
    await session.execute(
        update(ReminderProviderDelivery)
        .where(
            ReminderProviderDelivery.notification_id.in_(expired_notifications),
            ReminderProviderDelivery.status == "pending",
        )
        .values(status="skipped", locked_at=None, last_error="expired")
    )
    has_pending_delivery = (
        select(ReminderProviderDelivery.id)
        .where(
            ReminderProviderDelivery.notification_id == ReminderNotification.id,
            ReminderProviderDelivery.status == "pending",
        )
        .exists()
    )
    result = await session.execute(
        delete(ReminderNotification).where(
            ReminderNotification.created_at < cutoff,
            ~has_pending_delivery,
        )
    )
    return int(cast(CursorResult[Any], result).rowcount or 0)


async def dispatch_pending(
    factory: async_sessionmaker[AsyncSession],
    runtime: RuntimeSettings,
    *,
    limit: int = 200,
) -> int:
    """领取并投递已登记提供商的 pending outbox，失败独立退避重试。"""
    from meridian.plugins.loader import plugins_are_loaded

    if not plugins_are_loaded():
        return 0
    now = get_clock().now()
    providers = registered_reminder_providers()
    claims = await _claim_deliveries(factory, frozenset(providers), now, limit=limit)
    semaphore = Semaphore(_MAX_CONCURRENCY)

    async def _send(claim: tuple[int, str]) -> None:
        async with semaphore:
            provider = providers.get(claim[1])
            if provider is None:
                return
            await _deliver_one(factory, runtime, claim[0], provider)

    await gather(*(_send(claim) for claim in claims))
    return len(claims)


async def _claim_deliveries(
    factory: async_sessionmaker[AsyncSession],
    provider_ids: frozenset[str],
    now: datetime,
    *,
    limit: int,
) -> list[tuple[int, str]]:
    """使用 SKIP LOCKED 领取一批未完成的提供商投递任务。"""
    from meridian.plugins.loader import get_loaded_plugins

    stmt = select(ReminderProviderDelivery).where(
        ReminderProviderDelivery.status == "pending",
        ReminderProviderDelivery.next_attempt_at <= now,
        or_(
            ReminderProviderDelivery.locked_at.is_(None),
            ReminderProviderDelivery.locked_at <= now - _CLAIM_LEASE,
        ),
    )
    if get_loaded_plugins().recovering:
        # 在限量领取前排除暂不可用的插件定义，以免影响其他提供商。
        type_ids = [
            *registered_reminder_types(),
            DIRECT_REMINDER_TYPE,
            *(f"{DIRECT_PLUGIN_PREFIX}{key}" for key in get_loaded_plugins().plugins),
        ]
        missing_type = (
            select(ReminderNotification.id)
            .where(
                ReminderNotification.id == ReminderProviderDelivery.notification_id,
                ReminderNotification.type.startswith(PLUGIN_KIND_PREFIX, autoescape=True),
                ReminderNotification.type.not_in(type_ids),
            )
            .exists()
        )
        stmt = stmt.where(
            or_(
                ~ReminderProviderDelivery.provider_id.startswith(
                    PLUGIN_KIND_PREFIX, autoescape=True
                ),
                ReminderProviderDelivery.provider_id.in_(sorted(provider_ids)),
            ),
            ~missing_type,
        )
    stmt = (
        stmt.order_by(ReminderProviderDelivery.id)
        .limit(max(1, min(limit, 1_000)))
        .with_for_update(skip_locked=True)
    )
    async with session_scope(factory) as session:
        rows = (await session.scalars(stmt)).all()
        claims: list[tuple[int, str]] = []
        for row in rows:
            if row.provider_id not in provider_ids:
                row.status = "skipped"
                row.locked_at = None
                log.warning(
                    "meridian.reminders.provider_missing_skip",
                    delivery_id=row.id,
                    provider_id=row.provider_id,
                )
                continue
            row.locked_at = now
            claims.append((row.id, row.provider_id))
        return claims


async def _deliver_one(
    factory: async_sessionmaker[AsyncSession],
    runtime: RuntimeSettings,
    delivery_id: int,
    provider: ReminderProvider,
) -> None:
    """单独处理一个 provider；异常只更新本 provider 的重试状态。"""
    try:
        async with timeout(_SEND_TIMEOUT_SECONDS), session_scope(factory) as session:
            delivery = await session.scalar(
                select(ReminderProviderDelivery)
                .where(ReminderProviderDelivery.id == delivery_id)
                .with_for_update()
            )
            if delivery is None or delivery.status != "pending":
                return
            notification = await session.get(ReminderNotification, delivery.notification_id)
            if notification is None:
                delivery.status = "skipped"
                delivery.locked_at = None
                return
            delivery_allowed = await _delivery_is_enabled(session, delivery, notification, provider)
            if not delivery_allowed:
                delivery.status = "skipped"
                delivery.locked_at = None
                return
            message = ReminderMessage(
                id=str(notification.id),
                type=(
                    DIRECT_REMINDER_TYPE
                    if notification.type.startswith(DIRECT_PLUGIN_PREFIX)
                    else notification.type
                ),
                title=notification.title,
                body=notification.body,
                tag=notification.tag,
            )
            await provider.sender(
                ReminderProviderContext(
                    session=session,
                    user_id=notification.user_id,
                    message=message,
                    runtime=runtime,
                    notification=notification,
                )
            )
            delivery.status = "sent"
            delivery.sent_at = get_clock().now()
            delivery.locked_at = None
            delivery.last_error = None
    except Exception as exc:
        await _record_failure(factory, delivery_id, provider.id, exc)


async def _record_failure(
    factory: async_sessionmaker[AsyncSession],
    delivery_id: int,
    provider_id: str,
    error: Exception,
) -> None:
    """记录本 provider 的失败并按有界指数退避安排重试。"""
    attempt: int | None = None
    async with session_scope(factory) as session:
        delivery = await session.scalar(
            select(ReminderProviderDelivery)
            .where(ReminderProviderDelivery.id == delivery_id)
            .with_for_update()
        )
        if delivery is None or delivery.status != "pending":
            return
        delivery.attempts += 1
        delay = min(3_600, 15 * (2 ** min(delivery.attempts - 1, 8)))
        delivery.next_attempt_at = get_clock().now() + timedelta(seconds=delay)
        delivery.locked_at = None
        delivery.last_error = type(error).__name__[:120]
        attempt = delivery.attempts
    log.error(
        "meridian.reminders.provider_failed",
        provider_id=provider_id,
        delivery_id=delivery_id,
        attempt=attempt,
        error_type=type(error).__name__,
    )


def _provider_is_active(provider: ReminderProvider) -> bool:
    """检查提供商所属插件当前是否由管理员启用。"""
    return provider.owner_plugin_id is None or plugin_is_enabled(provider.owner_plugin_id)


async def _delivery_is_enabled(
    session: AsyncSession,
    delivery: ReminderProviderDelivery,
    notification: ReminderNotification,
    provider: ReminderProvider,
) -> bool:
    """发送前重查当前用户的插件开关、提供商开关和类型路由。"""
    plugins = PluginSettingsService()
    if provider.owner_plugin_id is not None and not await plugins.is_user_authorized(
        session, provider.owner_plugin_id, notification.user_id
    ):
        return False
    setting = await session.scalar(
        select(UserReminderSetting)
        .where(UserReminderSetting.user_id == notification.user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    config = {} if setting is None else setting.config
    if not isinstance(config, dict):
        raise RuntimeError("用户提醒配置不是 JSON 对象")
    providers = config.get("providers", {})
    if not isinstance(providers, dict):
        raise RuntimeError("提醒提供商配置不是 JSON 对象")
    enabled = providers.get(delivery.provider_id, provider.enabled_by_default)
    if not isinstance(enabled, bool):
        raise RuntimeError(f"提醒提供商 {delivery.provider_id} 的 enabled 配置格式损坏")
    if not enabled:
        return False
    if notification.type == DIRECT_REMINDER_TYPE:
        return True
    if notification.type.startswith(DIRECT_PLUGIN_PREFIX):
        return await plugins.is_user_enabled(
            session, notification.type.removeprefix(DIRECT_PLUGIN_PREFIX), notification.user_id
        )

    definition = registered_reminder_types().get(notification.type)
    if definition is None:
        log.warning(
            "meridian.reminders.type_missing_skip",
            notification_id=notification.id,
            type_id=notification.type,
            provider_id=delivery.provider_id,
        )
        return False
    types = config.get("types", {})
    if not isinstance(types, dict):
        raise RuntimeError("提醒类型配置不是 JSON 对象")
    type_config = types.get(notification.type, {})
    if not isinstance(type_config, dict):
        raise RuntimeError(f"提醒类型 {notification.type} 配置不是 JSON 对象")
    if definition.owner_plugin_id is not None and not await plugins.is_user_enabled(
        session, definition.owner_plugin_id, notification.user_id
    ):
        return False
    type_enabled = type_config.get("enabled", definition.enabled_by_default)
    if not isinstance(type_enabled, bool):
        raise RuntimeError(f"提醒类型 {notification.type} 的 enabled 配置格式损坏")
    if not type_enabled:
        return False
    selected = type_config.get("provider_ids", list(definition.provider_ids_by_default))
    if not isinstance(selected, list) or any(not isinstance(item, str) for item in selected):
        raise RuntimeError(f"提醒类型 {notification.type} 的 provider_ids 配置格式损坏")
    return delivery.provider_id in selected
