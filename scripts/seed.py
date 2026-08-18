"""演示数据：不经 HTTP 跑完写入管线闭环。"""

from __future__ import annotations

import asyncio
import sys
from datetime import timedelta

from sqlalchemy import select

from meridian.core.clock import get_clock
from meridian.core.config import get_settings
from meridian.core.errors import NotFoundError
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


async def seed() -> int:
    settings = get_settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    try:
        async with session_scope(factory) as session:
            runtime = await AppSettingsService().get_snapshot(session)
            users = UserService()
            try:
                user = await users.get_by_username(session, "seed")
            except NotFoundError:
                user = await users.create_user(
                    session,
                    username="seed",
                    password="seed-password",
                    display_name="Seed User",
                    tzid=runtime.users.default_tzid,
                    runtime=runtime,
                )
            collections = CollectionService()
            calendar, _contacts, _highlights = await collections.ensure_defaults(
                session, user.id, runtime
            )
            if calendar.slug != runtime.collections.default_calendar_slug:
                sys.stderr.write("seed: 默认日历 slug 不正确\n")
                return 1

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
                sys.stderr.write("seed: 下个月没有展开实例\n")
                return 1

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
                sys.stderr.write("seed: 历史版本不足 2 条\n")
                return 1

            await resources.delete(session, resource_id=created.resource_id)
            restored = await resources.restore(session, resource_id=created.resource_id)
            occ_row = await session.scalar(
                select(CalendarOccurrence).where(
                    CalendarOccurrence.resource_id == restored.resource_id
                )
            )
            if occ_row is None:
                sys.stderr.write("seed: 恢复后投影为空\n")
                return 1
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
    finally:
        await engine.dispose()


def main() -> int:
    return asyncio.run(seed())


if __name__ == "__main__":
    raise SystemExit(main())
