"""Highlights 派生日历对账。"""

from __future__ import annotations

import time
import uuid
from dataclasses import replace

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import FrozenClock
from meridian.core.ids import new_href
from meridian.db.models.collection import DavCollection
from meridian.db.models.jobs import JobQueueItem
from meridian.db.models.resource import DavResource
from meridian.db.models.sync import CollectionChange
from meridian.db.types import JournalChangeType, SourceType
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.app_settings.service import AppSettingsService
from meridian.domain.highlights.rules import highlight_href, highlight_uid
from meridian.domain.highlights.service import HighlightsService
from meridian.domain.resources.schemas import PutResult
from meridian.domain.resources.service import ResourceService
from meridian.domain.users.service import UserService
from meridian.formats.ical.parse import parse
from tests.conftest import TEST_USER_TZID

pytestmark = pytest.mark.integration

WINDOW_YEARS = tuple(range(2025, 2032))


def _vcf(*, uid: str, fn: str, bday: str | None = None, extra: str = "") -> bytes:
    lines = ["BEGIN:VCARD", "VERSION:3.0", f"UID:{uid}", f"FN:{fn}", f"N:{fn};;;;"]
    if bday:
        lines.append(f"BDAY:{bday}")
    if extra:
        lines.append(extra.rstrip())
    lines.append("END:VCARD")
    return ("\n".join(lines) + "\n").encode()


async def _setup_user(
    session: AsyncSession, runtime: RuntimeSettings
) -> tuple[int, DavCollection, DavCollection]:
    user = await UserService().create_user(
        session,
        username=f"hl-{uuid.uuid4().hex[:12]}",
        password="pw",
        tzid=TEST_USER_TZID,
        runtime=runtime,
    )
    contacts = await session.scalar(
        select(DavCollection).where(
            DavCollection.user_id == user.id,
            DavCollection.slug == runtime.collections.default_contacts_slug,
            DavCollection.deleted_at.is_(None),
        )
    )
    highlights = await session.scalar(
        select(DavCollection).where(
            DavCollection.user_id == user.id,
            DavCollection.slug == runtime.collections.default_highlights_slug,
            DavCollection.deleted_at.is_(None),
        )
    )
    assert contacts is not None
    assert highlights is not None
    assert highlights.source_type == SourceType.GENERATED
    return user.id, contacts, highlights


async def _put_contact(
    session: AsyncSession,
    runtime: RuntimeSettings,
    collection_id: int,
    raw: bytes,
    *,
    href: str | None = None,
) -> PutResult:
    return await ResourceService(runtime).put(
        session,
        collection_id=collection_id,
        href=href or new_href(addressbook=True),
        raw_data=raw,
    )


async def _live(session: AsyncSession, highlights: DavCollection) -> list[DavResource]:
    stmt = select(DavResource).where(
        DavResource.collection_id == highlights.id,
        DavResource.deleted_at.is_(None),
    )
    return list((await session.scalars(stmt)).all())


def _birthday_uid(contact_uid: str, year: int) -> str:
    return highlight_uid(kind="birthday", contact_uid=contact_uid, year=year)


def _by_year(rows: list[DavResource], contact_uid: str, year: int) -> DavResource:
    uid = _birthday_uid(contact_uid, year)
    matched = [row for row in rows if row.uid == uid]
    assert len(matched) == 1, f"expected one event for {uid}, got {len(matched)}"
    return matched[0]


def _dtstart(resource: DavResource) -> str:
    prop = parse(resource.raw_data).master.get("DTSTART")
    assert prop is not None
    return prop.value


def _expected_uids(contact_uid: str, years: tuple[int, ...] = WINDOW_YEARS) -> set[str]:
    return {_birthday_uid(contact_uid, year) for year in years}


async def test_reconcile_contact_is_idempotent(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    frozen_clock: FrozenClock,
) -> None:
    _user_id, contacts, highlights = await _setup_user(db_session, runtime_settings)
    svc = HighlightsService(runtime_settings, clock=frozen_clock)
    created = await _put_contact(
        db_session,
        runtime_settings,
        contacts.id,
        _vcf(uid="alice-idempotent", fn="Alice", bday="2010-08-17"),
    )
    hook = await db_session.scalar(
        select(JobQueueItem).where(
            JobQueueItem.job_name == "highlights",
            JobQueueItem.dedupe_key == f"hook:highlights:contact:{created.resource_id}",
        )
    )
    assert hook is not None
    assert hook.state == "pending"

    await db_session.refresh(highlights)
    seq_before = highlights.sync_seq
    await svc.reconcile_contact(db_session, created.resource_id)
    await db_session.refresh(highlights)
    seq_after_first = highlights.sync_seq
    for _ in range(4):
        await svc.reconcile_contact(db_session, created.resource_id)
    await db_session.refresh(highlights)
    seq_after_fifth = highlights.sync_seq
    assert seq_after_first > seq_before
    assert seq_after_fifth == seq_after_first
    live = await _live(db_session, highlights)
    assert {row.uid for row in live} == _expected_uids("alice-idempotent")


async def test_change_birthday_replaces_events(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    frozen_clock: FrozenClock,
) -> None:
    _user_id, contacts, highlights = await _setup_user(db_session, runtime_settings)
    svc = HighlightsService(runtime_settings, clock=frozen_clock)
    contact_uid = "alice-bday-change"
    created = await _put_contact(
        db_session,
        runtime_settings,
        contacts.id,
        _vcf(uid=contact_uid, fn="Alice", bday="2010-08-17"),
    )
    await svc.reconcile_contact(db_session, created.resource_id)
    live_before = await _live(db_session, highlights)
    old_uids = {row.uid for row in live_before}
    assert old_uids == _expected_uids(contact_uid)
    assert {_dtstart(row)[4:] for row in live_before} == {"0817"}

    await _put_contact(
        db_session,
        runtime_settings,
        contacts.id,
        _vcf(uid=contact_uid, fn="Alice", bday="2011-08-18"),
        href=created.href,
    )
    await svc.reconcile_contact(db_session, created.resource_id)
    live = await _live(db_session, highlights)
    new_uids = {row.uid for row in live}
    assert new_uids == _expected_uids(contact_uid)
    assert old_uids - new_uids == set()
    years = []
    for row in live:
        assert row.uid is not None
        year = int(row.uid.rsplit("-", 1)[-1])
        years.append(year)
        assert _dtstart(row) == f"{year}0818"
        assert row.href == highlight_href(row.uid)
    assert sorted(years) == list(WINDOW_YEARS)
    assert len(years) == len(set(years))
    event_2026 = _by_year(live, contact_uid, 2026)
    assert parse(event_2026.raw_data).summary == "Alice 生日 [15周年]"


async def test_delete_bday_removes_events(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    frozen_clock: FrozenClock,
) -> None:
    _user_id, contacts, highlights = await _setup_user(db_session, runtime_settings)
    svc = HighlightsService(runtime_settings, clock=frozen_clock)
    contact_uid = "alice-no-bday"
    created = await _put_contact(
        db_session,
        runtime_settings,
        contacts.id,
        _vcf(uid=contact_uid, fn="Alice", bday="2010-08-17"),
    )
    await svc.reconcile_contact(db_session, created.resource_id)
    hrefs = {row.href for row in await _live(db_session, highlights)}
    assert hrefs

    await _put_contact(
        db_session,
        runtime_settings,
        contacts.id,
        _vcf(uid=contact_uid, fn="Alice"),
        href=created.href,
    )
    await svc.reconcile_contact(db_session, created.resource_id)
    assert await _live(db_session, highlights) == []

    deleted = list(
        (
            await db_session.scalars(
                select(CollectionChange).where(
                    CollectionChange.collection_id == highlights.id,
                    CollectionChange.change_type == JournalChangeType.DELETE,
                    CollectionChange.href.in_(hrefs),
                )
            )
        ).all()
    )
    assert {row.href for row in deleted} == hrefs


async def test_rename_updates_summary_keeps_uid(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    frozen_clock: FrozenClock,
) -> None:
    _user_id, contacts, highlights = await _setup_user(db_session, runtime_settings)
    svc = HighlightsService(runtime_settings, clock=frozen_clock)
    contact_uid = "alice-rename"
    created = await _put_contact(
        db_session,
        runtime_settings,
        contacts.id,
        _vcf(uid=contact_uid, fn="Alice", bday="2010-08-17"),
    )
    await svc.reconcile_contact(db_session, created.resource_id)
    uid_2026 = _birthday_uid(contact_uid, 2026)
    href_2026 = highlight_href(uid_2026)
    before = _by_year(await _live(db_session, highlights), contact_uid, 2026)
    assert before.uid == uid_2026
    assert before.href == href_2026

    await _put_contact(
        db_session,
        runtime_settings,
        contacts.id,
        _vcf(uid=contact_uid, fn="Alicia", bday="2010-08-17"),
        href=created.href,
    )
    await svc.reconcile_contact(db_session, created.resource_id)
    after = _by_year(await _live(db_session, highlights), contact_uid, 2026)
    assert after.uid == uid_2026
    assert after.href == href_2026
    assert parse(after.raw_data).summary == "Alicia 生日 [16周年]"


async def test_no_year_birthday_has_no_age(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    frozen_clock: FrozenClock,
) -> None:
    _user_id, contacts, highlights = await _setup_user(db_session, runtime_settings)
    svc = HighlightsService(runtime_settings, clock=frozen_clock)
    contact_uid = "alice-noyear"
    created = await _put_contact(
        db_session,
        runtime_settings,
        contacts.id,
        _vcf(uid=contact_uid, fn="Alice", bday="--0817"),
    )
    await svc.reconcile_contact(db_session, created.resource_id)
    live = await _live(db_session, highlights)
    assert len(live) == 7
    assert {row.uid for row in live} == _expected_uids(contact_uid)
    for row in live:
        summary = parse(row.raw_data).summary
        assert summary == "Alice 生日"
        assert "岁" not in (summary or "")


async def test_age_per_year_not_rewritten(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    frozen_clock: FrozenClock,
) -> None:
    _user_id, contacts, highlights = await _setup_user(db_session, runtime_settings)
    svc = HighlightsService(runtime_settings, clock=frozen_clock)
    contact_uid = "alice-ages"
    created = await _put_contact(
        db_session,
        runtime_settings,
        contacts.id,
        _vcf(uid=contact_uid, fn="Alice", bday="2010-08-17"),
    )
    await svc.reconcile_contact(db_session, created.resource_id)
    live = await _live(db_session, highlights)
    event_2025 = _by_year(live, contact_uid, 2025)
    event_2026 = _by_year(live, contact_uid, 2026)
    assert event_2025.uid != event_2026.uid
    assert event_2025.href != event_2026.href
    assert "15周年" in (parse(event_2025.raw_data).summary or "")
    assert "16周年" in (parse(event_2026.raw_data).summary or "")

    await svc.reconcile_contact(db_session, created.resource_id)
    again = _by_year(await _live(db_session, highlights), contact_uid, 2025)
    assert parse(again.raw_data).summary == "Alice 生日 [15周年]"
    assert "16周年" not in (parse(again.raw_data).summary or "")


async def test_feb29_leap_and_nonleap_dtstart(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    frozen_clock: FrozenClock,
) -> None:
    runtime = replace(
        runtime_settings,
        highlights=replace(runtime_settings.highlights, past_window_years=2),
    )
    _user_id, contacts, highlights = await _setup_user(db_session, runtime)
    svc = HighlightsService(runtime, clock=frozen_clock)
    contact_uid = "alice-feb29"
    created = await _put_contact(
        db_session,
        runtime,
        contacts.id,
        _vcf(uid=contact_uid, fn="Alice", bday="2000-02-29"),
    )
    await svc.reconcile_contact(db_session, created.resource_id)
    live = await _live(db_session, highlights)
    leap = _by_year(live, contact_uid, 2024)
    nonleap = _by_year(live, contact_uid, 2026)
    leap_parsed = parse(leap.raw_data)
    nonleap_parsed = parse(nonleap.raw_data)
    leap_start = leap_parsed.master.get("DTSTART")
    nonleap_start = nonleap_parsed.master.get("DTSTART")
    assert leap_start is not None and leap_start.value == "20240229"
    assert nonleap_start is not None and nonleap_start.value == "20260228"
    assert nonleap_parsed.description is not None
    assert "实际日期为 2 月 29 日" in nonleap_parsed.description


async def test_contact_delete_cascades_hard_delete(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    frozen_clock: FrozenClock,
) -> None:
    _user_id, contacts, highlights = await _setup_user(db_session, runtime_settings)
    svc = HighlightsService(runtime_settings, clock=frozen_clock)
    created = await _put_contact(
        db_session,
        runtime_settings,
        contacts.id,
        _vcf(uid="alice-delete", fn="Alice", bday="2010-08-17"),
    )
    await svc.reconcile_contact(db_session, created.resource_id)
    generated = await _live(db_session, highlights)
    assert generated
    generated_ids = [row.id for row in generated]
    hrefs = {row.href for row in generated}

    await ResourceService(runtime_settings).delete(db_session, resource_id=created.resource_id)
    await svc.reconcile_contact(db_session, created.resource_id)
    for resource_id in generated_ids:
        assert await db_session.get(DavResource, resource_id) is None
    assert await _live(db_session, highlights) == []

    deleted = list(
        (
            await db_session.scalars(
                select(CollectionChange).where(
                    CollectionChange.collection_id == highlights.id,
                    CollectionChange.change_type == JournalChangeType.DELETE,
                    CollectionChange.href.in_(hrefs),
                )
            )
        ).all()
    )
    assert {row.href for row in deleted} == hrefs


async def test_reconcile_user_purges_deleted_contact_events_only(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    frozen_clock: FrozenClock,
) -> None:
    user_id, contacts, highlights = await _setup_user(db_session, runtime_settings)
    svc = HighlightsService(runtime_settings, clock=frozen_clock)
    deleted = await _put_contact(
        db_session,
        runtime_settings,
        contacts.id,
        _vcf(uid="orphan-delete", fn="Deleted", bday="2010-08-17"),
    )
    kept = await _put_contact(
        db_session,
        runtime_settings,
        contacts.id,
        _vcf(uid="orphan-keep", fn="Kept", bday="2010-08-17"),
    )
    await svc.reconcile_user(db_session, user_id)
    assert {row.generated_from_id for row in await _live(db_session, highlights)} == {
        deleted.resource_id,
        kept.resource_id,
    }

    await ResourceService(runtime_settings).delete(db_session, resource_id=deleted.resource_id)
    detached = next(
        row
        for row in await _live(db_session, highlights)
        if row.generated_from_id == deleted.resource_id
    )
    detached.generated_from_id = None
    await db_session.flush()
    await svc.reconcile_user(db_session, user_id)
    remaining = await _live(db_session, highlights)
    assert remaining
    assert {row.generated_from_id for row in remaining} == {kept.resource_id}


async def test_contact_restore_regenerates_events(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    frozen_clock: FrozenClock,
) -> None:
    _user_id, contacts, highlights = await _setup_user(db_session, runtime_settings)
    svc = HighlightsService(runtime_settings, clock=frozen_clock)
    resources = ResourceService(runtime_settings)
    contact_uid = "alice-restore"
    created = await _put_contact(
        db_session,
        runtime_settings,
        contacts.id,
        _vcf(uid=contact_uid, fn="Alice", bday="2010-08-17"),
    )
    await svc.reconcile_contact(db_session, created.resource_id)
    assert len(await _live(db_session, highlights)) == 7

    await resources.delete(db_session, resource_id=created.resource_id)
    await svc.reconcile_contact(db_session, created.resource_id)
    assert await _live(db_session, highlights) == []

    await resources.restore(db_session, resource_id=created.resource_id)
    await svc.reconcile_contact(db_session, created.resource_id)
    live = await _live(db_session, highlights)
    assert {row.uid for row in live} == _expected_uids(contact_uid)


async def test_window_shrink_hard_deletes_future_years(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    frozen_clock: FrozenClock,
) -> None:
    _user_id, contacts, highlights = await _setup_user(db_session, runtime_settings)
    svc = HighlightsService(runtime_settings, clock=frozen_clock)
    contact_uid = "alice-window"
    await _put_contact(
        db_session,
        runtime_settings,
        contacts.id,
        _vcf(uid=contact_uid, fn="Alice", bday="2010-08-17"),
    )
    await svc.reconcile_user(db_session, _user_id)
    live = await _live(db_session, highlights)
    years = {int(row.uid.rsplit("-", 1)[-1]) for row in live if row.uid}
    assert years == set(WINDOW_YEARS)

    gone_years = (2028, 2029, 2030, 2031)
    gone = [_by_year(live, contact_uid, year) for year in gone_years]
    gone_ids = [row.id for row in gone]
    gone_hrefs = {row.href for row in gone}

    runtime2 = replace(
        runtime_settings,
        highlights=replace(runtime_settings.highlights, future_window_years=1),
    )
    await HighlightsService(runtime2, clock=frozen_clock).reconcile_user(db_session, _user_id)
    remaining = await _live(db_session, highlights)
    remaining_years = {int(row.uid.rsplit("-", 1)[-1]) for row in remaining if row.uid}
    assert remaining_years == {2025, 2026, 2027}
    for resource_id in gone_ids:
        assert await db_session.get(DavResource, resource_id) is None

    deleted = list(
        (
            await db_session.scalars(
                select(CollectionChange).where(
                    CollectionChange.collection_id == highlights.id,
                    CollectionChange.change_type == JournalChangeType.DELETE,
                    CollectionChange.href.in_(gone_hrefs),
                )
            )
        ).all()
    )
    assert {row.href for row in deleted} == gone_hrefs


@pytest.mark.slow
async def test_reconcile_user_performance(
    db_session: AsyncSession,
    runtime_settings: RuntimeSettings,
    frozen_clock: FrozenClock,
) -> None:
    user_id, contacts, _highlights = await _setup_user(db_session, runtime_settings)
    svc = HighlightsService(runtime_settings, clock=frozen_clock)
    for index in range(100):
        day = (index % 28) + 1
        year = 1990 + index
        await _put_contact(
            db_session,
            runtime_settings,
            contacts.id,
            _vcf(
                uid=f"perf-{index:03d}",
                fn=f"Person {index}",
                bday=f"{year:04d}-08-{day:02d}",
            ),
        )

    started = time.perf_counter()
    await svc.reconcile_user(db_session, user_id)
    # 共享 meridian_test 会累积其它用例提交的行，2s 在脏库上不稳定。
    assert time.perf_counter() - started < 5.0

    started = time.perf_counter()
    await svc.reconcile_user(db_session, user_id)
    assert time.perf_counter() - started < 5.0


async def test_on_change_enqueues_highlights_job(db_session: AsyncSession) -> None:
    import meridian.jobs.tasks  # noqa: F401

    await AppSettingsService().set(
        db_session,
        "highlights.future_window_years",
        2,
        actor_id=None,
        apply=True,
    )
    job = await db_session.scalar(
        select(JobQueueItem).where(
            JobQueueItem.job_name == "highlights",
            JobQueueItem.dedupe_key == "on_change:highlights",
        )
    )
    assert job is not None
    assert job.state == "pending"
