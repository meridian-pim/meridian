"""标签改写任务：分块提交、可重跑。"""

from __future__ import annotations

import uuid
from collections.abc import Mapping

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import meridian.jobs.tasks  # noqa: F401
from meridian.core.config import Settings
from meridian.core.ids import new_href
from meridian.core.job_registry import JOBS
from meridian.db.models.collection import DavCollection
from meridian.db.models.jobs import JobQueueItem, JobRun
from meridian.db.models.resource import DavResource
from meridian.db.session import create_engine, create_session_factory, session_scope
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.jobs.service import JobService
from meridian.domain.resources.schemas import WriteMeta
from meridian.domain.resources.service import ResourceService
from meridian.domain.tags.repository import TagRepository
from meridian.domain.tags.schemas import normalize_tag_name
from meridian.domain.tags.service import TagService
from meridian.domain.users.service import UserService
from meridian.formats.ical.parse import parse as parse_ical
from meridian.jobs.context import JobContext
from meridian.jobs.tasks.tags import CHUNK_SIZE, JOB_NAME
from meridian.jobs.tasks.tags import run as run_tags_rewrite
from tests.conftest import TEST_USER_TZID

pytestmark = pytest.mark.integration

_HIGH_PRIORITY = 10_000
_WORKER_ID = "tags-jobs-test"

EVENT = """BEGIN:VCALENDAR
PRODID:-//Meridian//test//EN
VERSION:2.0
BEGIN:VEVENT
UID:{uid}
DTSTART;TZID=Asia/Shanghai:20260907T090000
DTEND;TZID=Asia/Shanghai:20260907T100000
SUMMARY:tagged event
CATEGORIES:{categories}
END:VEVENT
END:VCALENDAR
"""


async def _purge_jobs(factory: async_sessionmaker[AsyncSession]) -> None:
    async with session_scope(factory) as session:
        await session.execute(delete(JobRun).where(JobRun.job_name == JOB_NAME))
        await session.execute(delete(JobQueueItem).where(JobQueueItem.job_name == JOB_NAME))


async def _user_and_calendar(
    session: AsyncSession, runtime: RuntimeSettings
) -> tuple[int, DavCollection]:
    user = await UserService().create_user(
        session,
        username=f"tag-job-{uuid.uuid4().hex[:12]}",
        password="pw",
        tzid=TEST_USER_TZID,
        runtime=runtime,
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


async def _claim_context(
    factory: async_sessionmaker[AsyncSession],
    payload: Mapping[str, object],
) -> JobContext:
    async with session_scope(factory) as session:
        item = await JobService().enqueue(
            session,
            JOB_NAME,
            payload=dict(payload),
            priority=_HIGH_PRIORITY,
            dedupe_key=f"{JOB_NAME}-{uuid.uuid4().hex}",
        )
        claimed = await JobService().claim(session, worker_id=_WORKER_ID)
        assert claimed is not None
        claimed_item, run = claimed
        assert claimed_item.id == item.id
        return JobContext(
            factory=factory,
            run_id=run.id,
            queue_id=claimed_item.id,
            worker_id=_WORKER_ID,
            job_name=JOB_NAME,
            payload=dict(claimed_item.payload),
            descriptor=JOBS.get(JOB_NAME),
        )


def _categories(raw: str) -> list[str]:
    return [normalize_tag_name(item) for item in parse_ical(raw).categories]


async def test_tag_rewrite_job_chunks_and_is_idempotent(
    integration_settings: Settings,
    migrated_database: None,
    runtime_settings: RuntimeSettings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del migrated_database
    monkeypatch.setattr("meridian.jobs.tasks.tags.CHUNK_SIZE", 2)
    assert CHUNK_SIZE == 50
    chunk_sizes: list[int] = []
    original = TagService.rewrite_chunk

    async def _count_chunk(
        self: TagService,
        session: AsyncSession,
        user_id: int,
        name: str,
        *,
        new_display: str | None,
        runtime: RuntimeSettings,
        meta: WriteMeta,
        limit: int,
    ) -> int:
        n = await original(
            self,
            session,
            user_id,
            name,
            new_display=new_display,
            runtime=runtime,
            meta=meta,
            limit=limit,
        )
        chunk_sizes.append(n)
        return n

    monkeypatch.setattr(TagService, "rewrite_chunk", _count_chunk)

    engine = create_engine(integration_settings)
    factory = create_session_factory(engine)
    try:
        await _purge_jobs(factory)
        async with session_scope(factory) as session:
            user_id, calendar = await _user_and_calendar(session, runtime_settings)
            writer = ResourceService(runtime_settings)
            meta = WriteMeta(actor_id=user_id, source="rest")
            ids: list[int] = []
            for index in range(3):
                created = await writer.put(
                    session,
                    collection_id=calendar.id,
                    href=new_href(),
                    raw_data=EVENT.format(
                        uid=f"chunk-{index}@meridian.test", categories="STUDY,AMC10"
                    ),
                    meta=meta,
                )
                ids.append(created.resource_id)
            tag = await TagRepository().get_by_name(session, user_id, "study")
            assert tag is not None
            assert await TagRepository().count_live_resources(session, tag.id) == 3

        payload = {
            "user_id": user_id,
            "name": "study",
            "new_name": "homework",
            "apply_color": False,
            "target_existed": False,
        }
        ctx = await _claim_context(factory, payload)
        await run_tags_rewrite(ctx)
        assert chunk_sizes == [2, 1, 0]

        async with session_scope(factory) as session:
            assert await TagRepository().get_by_name(session, user_id, "study") is None
            surviving = await TagRepository().get_by_name(session, user_id, "homework")
            assert surviving is not None
            for resource_id in ids:
                resource = await session.get(DavResource, resource_id)
                assert resource is not None
                assert _categories(resource.raw_data) == ["homework", "amc10"]
                names = [
                    row.name for row in await TagService().list_for_resource(session, resource_id)
                ]
                assert names == ["amc10", "homework"]
            run = await JobService().get_run(session, ctx.run_id)
            assert run.progress.get("done") == 3
            assert run.progress.get("total") == 3

        ctx_again = await _claim_context(factory, payload)
        await run_tags_rewrite(ctx_again)

        async with session_scope(factory) as session:
            assert await TagRepository().get_by_name(session, user_id, "study") is None
            surviving = await TagRepository().get_by_name(session, user_id, "homework")
            assert surviving is not None
            for resource_id in ids:
                resource = await session.get(DavResource, resource_id)
                assert resource is not None
                assert _categories(resource.raw_data) == ["homework", "amc10"]
            run = await JobService().get_run(session, ctx_again.run_id)
            assert run.progress.get("done") == 0
            assert run.progress.get("total") == 0
    finally:
        await _purge_jobs(factory)
        await engine.dispose()
