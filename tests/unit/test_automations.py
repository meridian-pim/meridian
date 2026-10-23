"""自动化规则匹配器仅接受明确定义的字段条件。"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest

from meridian.core.errors import InvalidPayloadError
from meridian.core.job_registry import JOBS
from meridian.db.models.automation import AutomationRule
from meridian.domain.automations.schemas import AutomationRuleIn
from meridian.domain.automations.service import AutomationService, matches, next_scheduled_time
from meridian.jobs.tasks.automation import JOB_NAME

pytestmark = pytest.mark.unit


def _rule(match: dict[str, object]) -> AutomationRule:
    return AutomationRule(
        name="test",
        enabled=True,
        trigger_type="on_change",
        trigger_config={"components": ["VEVENT", "VTODO"]},
        match=match,
        script="async def run(event, api): pass",
    )


def test_resource_match_has_component_and_case_insensitive_substring() -> None:
    rule = _rule({"component": "VEVENT", "change_type": "create"})
    assert matches(rule, {"component": "VEVENT", "change_type": "create"})
    assert not matches(rule, {"component": "VTODO", "change_type": "create"})
    assert matches(
        _rule({"summary": "meeting"}), {"component": "VEVENT", "summary": "Team Meeting"}
    )


def test_interval_validation_rejects_unsafe_or_unbounded_values() -> None:
    valid = AutomationRuleIn(
        name="timer",
        trigger_type="interval",
        trigger_config={"seconds": 60},
        script="async def run(event, api):\n    return None",
    )
    AutomationService._validate(valid)
    invalid = valid.model_copy(update={"trigger_config": {"seconds": 1}})
    with pytest.raises(InvalidPayloadError, match="interval seconds"):
        AutomationService._validate(invalid)


def test_webhook_secret_is_verified_by_digest_without_storing_plaintext() -> None:
    secret = "one-time-token"
    rule = AutomationRule(
        name="hook",
        enabled=True,
        trigger_type="webhook",
        trigger_config={},
        match={},
        script="async def run(event, api): pass",
        secret_hash=hashlib.sha256(secret.encode()).hexdigest(),
    )
    assert AutomationService.verify_secret(rule, secret)
    assert not AutomationService.verify_secret(rule, "wrong")


def test_interval_schedule_is_timezone_aware_and_bounded() -> None:
    rule = AutomationRule(
        name="timer",
        enabled=True,
        trigger_type="interval",
        trigger_config={"seconds": 60},
        match={},
        script="async def run(event, api): pass",
    )
    now = datetime(2026, 10, 22, tzinfo=UTC)
    assert next_scheduled_time(rule, now) == datetime(2026, 10, 22, 0, 1, tzinfo=UTC)


@pytest.mark.asyncio
async def test_job_source_writes_do_not_enqueue_feedback_triggers() -> None:
    session = AsyncMock()
    await AutomationService().enqueue_resource_write(
        session,
        user_id=3,
        resource_id=9,
        component="VTODO",
        etag='"task-v1"',
        change_type="update",
        source="job",
    )
    session.scalars.assert_not_awaited()


def test_automation_job_reuses_worker_timeout_and_retry_contract() -> None:
    descriptor = JOBS.get(JOB_NAME)
    assert descriptor.timeout_seconds == 30
    assert descriptor.max_attempts == 3
