"""后台任务：occurrence 窗口滚动与保留策略清理。"""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import FrozenClock
from meridian.core.config import Settings
from meridian.core.errors import InvalidSyncTokenError
from meridian.core.ids import new_href
from meridian.db.models.calendar_index import CalendarOccurrence
from meridian.db.models.collection import DavCollection
from meridian.db.models.resource import DavResource
from meridian.db.models.sync import CollectionChange
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.maintenance.service import CleanupService
from meridian.domain.resources.service import ResourceService
from meridian.domain.sync_journal.service import SyncJournalService
from meridian.domain.users.service import UserService
from meridian.jobs.tasks.occurrence_window import run_occurrence_window
from meridian.main import create_app
from tests.conftest import TEST_USER_TZID

pytestmark = pytest.mark.integration

SAMPLE_RECURRING = b"""BEGIN:VCALENDAR
PRODID:-//Meridian//jobs-test//EN
VERSION:2.0
BEGIN:VEVENT
UID:jobs-rrule@meridian.test
DTSTART;TZID=Asia/Shanghai:20260907T090000
DTEND;TZID=Asia/Shanghai:20260907T100000
SUMMARY:occurrence window
RRULE:FREQ=WEEKLY;COUNT=8
END:VEVENT
END:VCALENDAR
"""

SAMPLE_ONCE = b"""BEGIN:VCALENDAR
PRODID:-//Meridian//jobs-test//EN
VERSION:2.0
BEGIN:VEVENT
UID:jobs-once@meridian.test
DTSTART:20260901T010000Z
DTEND:20260901T020000Z
SUMMARY:live
END:VEVENT
END:VCALENDAR
"""


async def _user_and_calendar(
    session: AsyncSession, runtime: RuntimeSettings
) -> tuple[int, DavCollection]:
    name = f"jobs-{uuid.uuid4().hex[:12]}"
    user = await UserService().create_user(
        session, username=name, password="pw", tzid=TEST_USER_TZID, runtime=runtime
    )
    calendar = await session.scalar(
        select(DavCollection).where(
            DavCollection.user_id == user.id,
            DavCollection.slug == "calendar",
            DavCollection.deleted_at.is_(None),
        )
    )
    assert calendar is not None
    return user.id, calendar


def _event(uid: str, summary: str = "s") -> bytes:
    return (
        "BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VEVENT\n"
        f"UID:{uid}\nDTSTART:20260901T010000Z\nDTEND:20260901T020000Z\n"
        f"SUMMARY:{summary}\nEND:VEVENT\nEND:VCALENDAR\n"
    ).encode()


async def test_cleanup_raises_min_valid_seq_and_deletes_old_changes(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    frozen_clock: FrozenClock,
) -> None:
    _user_id, calendar = await _user_and_calendar(db_session, runtime_settings)
    service = ResourceService(runtime_settings, clock=frozen_clock)
    await service.put(
        db_session,
        collection_id=calendar.id,
        href=new_href(),
        raw_data=_event("jobs-journal@meridian.test"),
    )
    await db_session.refresh(calendar)
    assert calendar.sync_seq == 1
    assert calendar.min_valid_seq == 0
    collection_id = calendar.id

    await db_session.execute(
        update(CollectionChange)
        .where(CollectionChange.collection_id == collection_id)
        .values(changed_at=frozen_clock.now() - timedelta(days=1))
    )
    await db_session.flush()

    stats = await CleanupService(clock=frozen_clock).purge(
        db_session,
        now=frozen_clock.now(),
        journal_days=0,
        tombstone_days=90,
        audit_log_days=180,
    )
    assert stats.journal_deleted == 1
    assert stats.collections_raised == 1

    remaining = await db_session.scalar(
        select(func.count())
        .select_from(CollectionChange)
        .where(CollectionChange.collection_id == collection_id)
    )
    assert remaining == 0
    cleaned = await db_session.get(DavCollection, collection_id)
    assert cleaned is not None
    assert cleaned.min_valid_seq == 1

    journal = SyncJournalService(clock=frozen_clock)
    with pytest.raises(InvalidSyncTokenError):
        journal.decode(journal.encode(cleaned.id, 0), cleaned)


async def test_cleanup_hard_deletes_old_tombstones_and_keeps_live_rows(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    frozen_clock: FrozenClock,
) -> None:
    _user_id, calendar = await _user_and_calendar(db_session, runtime_settings)
    service = ResourceService(runtime_settings, clock=frozen_clock)
    doomed = await service.put(
        db_session,
        collection_id=calendar.id,
        href=new_href(),
        raw_data=_event("jobs-tombstone@meridian.test"),
    )
    live = await service.put(
        db_session,
        collection_id=calendar.id,
        href=new_href(),
        raw_data=SAMPLE_ONCE,
    )
    await service.delete(db_session, resource_id=doomed.resource_id)

    resource = await db_session.get(DavResource, doomed.resource_id)
    assert resource is not None
    assert resource.deleted_at is not None
    resource.deleted_at = frozen_clock.now() - timedelta(days=1)
    await db_session.flush()

    stats = await CleanupService(clock=frozen_clock).purge(
        db_session,
        now=frozen_clock.now(),
        journal_days=90,
        tombstone_days=0,
        audit_log_days=180,
    )
    assert stats.tombstones_deleted == 1

    assert await db_session.get(DavResource, doomed.resource_id) is None
    kept = await db_session.get(DavResource, live.resource_id)
    assert kept is not None
    assert kept.deleted_at is None
    assert kept.raw_data


async def test_occurrence_window_rebuilds_recurring_put(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
) -> None:
    _user_id, calendar = await _user_and_calendar(db_session, runtime_settings)
    service = ResourceService(runtime_settings)
    created = await service.put(
        db_session,
        collection_id=calendar.id,
        href=new_href(),
        raw_data=SAMPLE_RECURRING,
    )
    before = await db_session.scalar(
        select(func.count())
        .select_from(CalendarOccurrence)
        .where(CalendarOccurrence.resource_id == created.resource_id)
    )
    assert before and before >= 1

    rebuilt = await run_occurrence_window(db_session, runtime_settings)
    assert rebuilt >= 1
    after = await db_session.scalar(
        select(func.count())
        .select_from(CalendarOccurrence)
        .where(CalendarOccurrence.resource_id == created.resource_id)
    )
    assert after == before


def test_create_app_does_not_start_scheduler_when_disabled(
    integration_settings: Settings, migrated_database: None
) -> None:
    del migrated_database
    assert integration_settings.scheduler_enabled is False
    app = create_app(integration_settings)
    with TestClient(app) as _client:
        assert getattr(app.state, "scheduler", None) is None
        assert getattr(app.state, "job_worker", None) is None
