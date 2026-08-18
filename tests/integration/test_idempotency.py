"""IdempotencyService：claim / bind 与 (user_id, scope, client_token) 隔离。"""

from __future__ import annotations

import uuid
from datetime import date

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.errors import ConflictError, InvalidPayloadError
from meridian.db.models.collection import DavCollection
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.events.schemas import EventFields
from meridian.domain.events.write import EventWriteService
from meridian.domain.idempotency.service import IdempotencyService
from meridian.domain.resources.schemas import WriteMeta
from meridian.domain.users.service import UserService
from tests.conftest import TEST_USER_TZID

pytestmark = pytest.mark.integration

_SCOPE = "event_create"
_TOKEN = "tok-1"


async def _create_user_id(session: AsyncSession, runtime: RuntimeSettings) -> int:
    name = f"idem-{uuid.uuid4().hex[:12]}"
    user = await UserService().create_user(
        session, username=name, password="pw", tzid=TEST_USER_TZID, runtime=runtime
    )
    return user.id


async def _user_and_calendar(
    session: AsyncSession, runtime: RuntimeSettings
) -> tuple[int, DavCollection]:
    user_id = await _create_user_id(session, runtime)
    calendar = await session.scalar(
        select(DavCollection).where(
            DavCollection.user_id == user_id,
            DavCollection.slug == "calendar",
            DavCollection.deleted_at.is_(None),
        )
    )
    assert calendar is not None
    return user_id, calendar


def _rest_meta(user_id: int) -> WriteMeta:
    return WriteMeta(source="rest", actor_id=user_id)


async def _create_event(
    session: AsyncSession,
    runtime: RuntimeSettings,
    user_id: int,
    collection_id: int,
) -> int:
    result = await EventWriteService(runtime).create(
        session,
        user_id,
        collection_id,
        EventFields(summary="idempotency", dtstart=date(2026, 8, 17), time_type="date"),
        _rest_meta(user_id),
    )
    return result.resource_id


async def test_first_claim_returns_none(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id = await _create_user_id(db_session, runtime_settings)
    owned = await IdempotencyService().claim(
        db_session, user_id=user_id, scope=_SCOPE, client_token=_TOKEN
    )
    assert owned is None


async def test_inflight_second_claim_raises_conflict(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id = await _create_user_id(db_session, runtime_settings)
    service = IdempotencyService()
    owned = await service.claim(db_session, user_id=user_id, scope=_SCOPE, client_token=_TOKEN)
    assert owned is None
    with pytest.raises(ConflictError, match="正在处理中") as exc_info:
        await service.claim(db_session, user_id=user_id, scope=_SCOPE, client_token=_TOKEN)
    assert exc_info.value.detail["scope"] == _SCOPE
    assert exc_info.value.detail["client_token"] == _TOKEN


async def test_claim_after_bind_returns_resource_id(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id, calendar = await _user_and_calendar(db_session, runtime_settings)
    resource_id = await _create_event(db_session, runtime_settings, user_id, calendar.id)
    service = IdempotencyService()
    owned = await service.claim(db_session, user_id=user_id, scope=_SCOPE, client_token=_TOKEN)
    assert owned is None
    await service.bind(
        db_session,
        user_id=user_id,
        scope=_SCOPE,
        client_token=_TOKEN,
        resource_id=resource_id,
    )
    replayed = await service.claim(db_session, user_id=user_id, scope=_SCOPE, client_token=_TOKEN)
    assert replayed == resource_id


async def test_different_scope_or_user_does_not_collide(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    service = IdempotencyService()
    user_a = await _create_user_id(db_session, runtime_settings)
    user_b = await _create_user_id(db_session, runtime_settings)
    first = await service.claim(
        db_session, user_id=user_a, scope="event_create", client_token=_TOKEN
    )
    other_scope = await service.claim(
        db_session, user_id=user_a, scope="todo_create", client_token=_TOKEN
    )
    other_user = await service.claim(
        db_session, user_id=user_b, scope="event_create", client_token=_TOKEN
    )
    assert first is None
    assert other_scope is None
    assert other_user is None


async def test_empty_client_token_rejected(
    db_session: AsyncSession, runtime_settings: RuntimeSettings
) -> None:
    user_id = await _create_user_id(db_session, runtime_settings)
    with pytest.raises(InvalidPayloadError, match="client_token 不能为空"):
        await IdempotencyService().claim(db_session, user_id=user_id, scope=_SCOPE, client_token="")
