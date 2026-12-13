"""演示数据：不经 HTTP 跑完写入管线闭环。"""

from __future__ import annotations

import asyncio
import sys
from datetime import timedelta

from sqlalchemy import select

from meridian.core.clock import get_clock
from meridian.core.config import get_settings
from meridian.core.errors import ConflictError
from meridian.core.ids import new_href
from meridian.db.models.calendar_index import CalendarOccurrence
from meridian.db.models.version import ResourceVersion
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.domain.app_settings.service import AppSettingsService
from meridian.domain.collections.service import CollectionService
from meridian.domain.resources.schemas import WriteMeta
from meridian.domain.resources.service import ResourceService
from meridian.domain.users.service import UserService
from meridian.formats.ical.serialize import set_master_text

SAMPLE = """BEGIN:VCALENDAR
PRODID:-//Meridian//seed//EN
VERSION:2.0
BEGIN:VEVENT
UID:seed-rrule-event@meridian.test
DTSTART;TZID=Asia/Shanghai:20260907T090000
DTEND;TZID=Asia/Shanghai:20260907T100000
SUMMARY:AMC 数论练习
CATEGORIES:STUDY,AMC10
RRULE:FREQ=WEEKLY;COUNT=8
X-MERIDIAN-TOPIC:number-theory
BEGIN:VALARM
TRIGGER:-PT30M
ACTION:DISPLAY
DESCRIPTION:Reminder
END:VALARM
END:VEVENT
END:VCALENDAR
""".encode()


class _SeedAbort(Exception):
    """演示数据完整性检查失败时用于回滚整个事务。"""


async def seed() -> int:
    settings = get_settings()
    if not settings.demo_seed_enabled:
        sys.stderr.write(
            "seed: 已拒绝；仅在隔离的开发/测试实例中设置 "
            "MERIDIAN_DEMO_SEED_ENABLED=true 后运行\n"
        )
        return 2
    if settings.demo_seed_password is None:
        sys.stderr.write(
            "seed: 缺少 MERIDIAN_DEMO_SEED_PASSWORD；请提供自己的演示账号口令\n"
        )
        return 2
    password = settings.demo_seed_password.get_secret_value()
    if len(password) < 12:
        sys.stderr.write("seed: 演示账号口令至少需要 12 个字符\n")
        return 2

    engine = create_engine(settings)
    factory = create_session_factory(engine)
    try:
        async with session_scope(factory) as session:
            runtime = await AppSettingsService().get_snapshot(session)
            users = UserService()
            try:
                user = await users.create_user(
                    session,
                    username="seed",
                    password=password,
                    display_name="Seed User",
                    tzid=runtime.users.default_tzid,
                    runtime=runtime,
                )
            except ConflictError:
                raise _SeedAbort(
                    "用户名 seed 已存在；为避免修改现有账号或写入其数据，已停止"
                ) from None
            collections = CollectionService()
            calendar, _contacts, _highlights = await collections.ensure_defaults(
                session, user.id, runtime
            )
            if calendar.slug != runtime.collections.default_calendar_slug:
                raise _SeedAbort("默认日历 slug 不正确")

            resources = ResourceService(runtime)
            href = new_href()
            created = await resources.put(
                session,
                collection_id=calendar.id,
                href=href,
                raw_data=SAMPLE,
                meta=WriteMeta(actor_id=user.id, source="import"),
            )
            window_start = get_clock().now()
            window_end = window_start + timedelta(days=40)
            occurrences = await resources.events.list_occurrences(
                session,
                [calendar.id],
                window_start,
                window_end,
                default_tzid=user.default_tzid,
            )
            if not occurrences:
                raise _SeedAbort("下个月没有展开实例")

            updated_raw = set_master_text(SAMPLE, "SUMMARY", "AMC 数论练习（改）")
            await resources.put(
                session,
                collection_id=calendar.id,
                href=href,
                raw_data=updated_raw,
                meta=WriteMeta(actor_id=user.id, source="import", if_match=created.etag),
            )
            versions = await resources.history.list_versions(session, created.resource_id)
            if len(versions) < 2:
                raise _SeedAbort("历史版本不足 2 条")

            await resources.delete(session, resource_id=created.resource_id)
            restored = await resources.restore(session, resource_id=created.resource_id)
            occ_row = await session.scalar(
                select(CalendarOccurrence).where(
                    CalendarOccurrence.resource_id == restored.resource_id
                )
            )
            if occ_row is None:
                raise _SeedAbort("恢复后投影为空")
            version_count = len(
                list(
                    (
                        await session.scalars(
                            select(ResourceVersion).where(
                                ResourceVersion.resource_id == restored.resource_id
                            )
                        )
                    ).all()
                )
            )
            sys.stdout.write(
                f"seed ok user={user.username} resource={restored.href} "
                f"versions={version_count} occurrences={len(occurrences)}\n"
            )
            return 0
    except _SeedAbort as exc:
        sys.stderr.write(f"seed: {exc}\n")
        return 1
    finally:
        await engine.dispose()


def main() -> int:
    return asyncio.run(seed())


if __name__ == "__main__":
    raise SystemExit(main())
