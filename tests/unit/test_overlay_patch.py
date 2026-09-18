"""覆盖层字段字典：PartialFields / EventFields 转换。"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from meridian.core.errors import InvalidPayloadError
from meridian.domain.overlay.patch import (
    event_fields_to_overlay_patch,
    partial_to_overlay_patch,
    task_fields_to_overlay_patch,
)
from meridian.formats.ical.from_fields import EventFields, PartialFields, TaskFields

pytestmark = pytest.mark.unit


def test_partial_to_overlay_patch_isoformat_and_skips_unset() -> None:
    start = datetime(2026, 9, 7, 9, 0, tzinfo=UTC)
    patch = partial_to_overlay_patch(PartialFields(summary="改标题", dtstart=start))
    assert patch == {"summary": "改标题", "dtstart": start.isoformat()}


def test_empty_partial_is_invalid() -> None:
    with pytest.raises(InvalidPayloadError, match="覆盖层补丁不能为空"):
        partial_to_overlay_patch(PartialFields())


def test_event_fields_patch_requires_dtstart() -> None:
    start = datetime(2026, 9, 7, 9, 0, tzinfo=UTC)
    patch = event_fields_to_overlay_patch(
        EventFields(summary="课", dtstart=start, time_type="zoned", tzid="UTC")
    )
    assert patch["dtstart"] == start.isoformat()
    assert patch["component_type"] == "VEVENT"


def test_task_fields_without_dtstart_rejected() -> None:
    with pytest.raises(InvalidPayloadError, match="覆盖层新增需要 dtstart"):
        task_fields_to_overlay_patch(TaskFields(summary="作业"))
